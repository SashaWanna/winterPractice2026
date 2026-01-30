function uploadImage() {
    const fileInput = document.getElementById('fileInput');
    const file = fileInput.files[0];
    if (!file) {
        alert('Выберите файл');
        return;
    }

    //Вывод изображения
    document.getElementById('originalImg').src = URL.createObjectURL(file);

    //Отправка на сервер
    const formData = new FormData();
    formData.append('file', file);

    document.getElementById('loading').style.display = 'inline';

    fetch('/upload', {
        method: 'POST',
        body: formData
    })
    .then(response => response.json())
    .then(data => {
        document.getElementById('loading').style.display = 'none';

        if (data.error) {
            alert('Ошибка: ' + data.error);
            return;
        }

        //Вывод результатов
        const stats = data.stats;
        document.getElementById('total_people').textContent = stats.total_people;
        document.getElementById('free_chairs').textContent = stats.free_chairs;
        document.getElementById('occupancy_percent').textContent = stats.occupancy_percent + '%';
        document.getElementById('resultImg').src = '/static/uploads/' + stats.result_filename + '?t=' + new Date().getTime();
        document.getElementById('results').style.display = 'block';
    })
    .catch(error => {
        document.getElementById('loading').style.display = 'none';
        alert('Ошибка при обработке изображения');
    });
}