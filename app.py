import cv2
import torch
import numpy as np
from flask import Flask, render_template, request, jsonify, send_from_directory, send_file
import json
from datetime import datetime
import os
import pandas as pd
from io import BytesIO

app = Flask(__name__)

# Загрузка модели
print("Загрузка модели YOLOv5...")
import sys

sys.path.insert(0, 'yolov5')
from yolov5.models.common import DetectMultiBackend

model = DetectMultiBackend('yolov5s.pt', device='cpu')
model.eval()
print("Модель загружена!")

# Папки
UPLOAD_FOLDER = 'static/uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# История
DB_FILE = 'history.json'

def is_center_inside(center, box):
    x, y = center
    x1, y1, x2, y2 = box
    return x1 <= x <= x2 and y1 <= y <= y2

def analyze_image(image_path, original_filename):
    img0 = cv2.imread(image_path)
    if img0 is None:
        return {'error': 'Не удалось загрузить изображение'}

    img = cv2.resize(img0, (640, 640))
    img = img[:, :, ::-1].transpose(2, 0, 1)
    img = np.ascontiguousarray(img)
    img = torch.from_numpy(img).float()
    img /= 255.0
    if img.ndimension() == 3:
        img = img.unsqueeze(0)

    from yolov5.utils.general import non_max_suppression
    with torch.no_grad():
        pred = model(img, augment=False)
        pred = non_max_suppression(pred[0], 0.25, 0.45)

    chairs = []
    people = []
    h, w = img0.shape[:2]

    for det in pred:
        if det is not None and len(det):
            for *xyxy, conf, cls in det:
                class_id = int(cls)
                class_name = model.names[class_id]

                x1, y1, x2, y2 = map(int, xyxy)
                x1 = int(x1 * w / 640)
                y1 = int(y1 * h / 640)
                x2 = int(x2 * w / 640)
                y2 = int(y2 * h / 640)

                if class_name == 'chair':
                    chairs.append({
                        'bbox': [x1, y1, x2, y2],
                        'center': [(x1 + x2) // 2, (y1 + y2) // 2]
                    })
                elif class_name == 'person':
                    people.append({'bbox': [x1, y1, x2, y2]})

    free_chairs = 0
    occupied_chairs = 0

    for chair in chairs:
        chair_center = chair['center']
        occupied = False

        for person in people:
            if is_center_inside(chair_center, person['bbox']):
                occupied = True
                break

        if occupied:
            occupied_chairs += 1
        else:
            free_chairs += 1

    for person in people:
        x1, y1, x2, y2 = person['bbox']
        cv2.rectangle(img0, (x1, y1), (x2, y2), (255, 0, 0), 2)

    for chair in chairs:
        x1, y1, x2, y2 = chair['bbox']
        chair_center = chair['center']

        occupied = False
        for person in people:
            if is_center_inside(chair_center, person['bbox']):
                occupied = True
                break

        if occupied:
            color = (0, 0, 255)
        else:
            color = (0, 255, 0)

        cv2.rectangle(img0, (x1, y1), (x2, y2), color, 2)

        cx, cy = chair['center']
        cv2.circle(img0, (cx, cy), 3, (255, 255, 255), -1)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    result_filename = f"result_{timestamp}_{original_filename}"
    output_path = os.path.join(UPLOAD_FOLDER, result_filename)
    cv2.imwrite(output_path, img0)

    total_people = len(people)

    if (total_people + free_chairs) > 0:
        occupancy_percent = int((total_people / (total_people + free_chairs)) * 100)
    else:
        occupancy_percent = 0

    return {
        'total_people': total_people,
        'free_chairs': free_chairs,
        'occupancy_percent': occupancy_percent,
        'image_result': result_filename,
        'original_filename': original_filename,
        'result_filename': result_filename,
        'timestamp': timestamp
    }


def save_to_history(stats):
    entry = {
        'timestamp': stats['timestamp'],
        'original_filename': stats['original_filename'],
        'result_filename': stats['result_filename'],
        'total_people': stats['total_people'],
        'free_chairs': stats['free_chairs'],
        'occupancy_percent': stats['occupancy_percent']
    }

    if not os.path.exists(DB_FILE):
        history = []
    else:
        try:
            with open(DB_FILE, 'r', encoding='utf-8') as f:
                history = json.load(f)
        except:
            history = []

    history.append(entry)

    with open(DB_FILE, 'w', encoding='utf-8') as f:
        json.dump(history, f, indent=2, ensure_ascii=False)


def generate_excel():
    try:
        with open(DB_FILE, 'r', encoding='utf-8') as f:
            history = json.load(f)
    except:
        history = []

    if not history:
        return None

    #DataFrame с нужными колонками
    df = pd.DataFrame(history)
    if 'result_filename' in df.columns:
        df = df.drop(columns=['result_filename'])

    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='История')

    output.seek(0)
    return output


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'Нет файла'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'Файл не выбран'}), 400

    original_filename = file.filename
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], original_filename)
    file.save(filepath)

    stats = analyze_image(filepath, original_filename)

    if 'error' in stats:
        return jsonify({'error': stats['error']}), 500

    save_to_history(stats)
    return jsonify({'stats': stats})


@app.route('/history')
def history_page():
    try:
        with open(DB_FILE, 'r', encoding='utf-8') as f:
            history = json.load(f)
    except:
        history = []

    return render_template('history.html', history=history)


@app.route('/download_excel')
def download_excel():
    """Скачивание Excel файла с историей"""
    excel_file = generate_excel()

    if excel_file is None:
        return "Нет данных для отчета", 404

    filename = f'отчет_анализ_зала_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'

    return send_file(
        excel_file,
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )


@app.route('/static/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


if __name__ == '__main__':
    print("===============================================")
    print("Анализ заполненности зала")
    print("Сервер: http://localhost:5000")
    print("===============================================")
    app.run(debug=False, port=5000)