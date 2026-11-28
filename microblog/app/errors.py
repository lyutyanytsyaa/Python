from flask import render_template
from app import app, db


# ---------- Помилка 404: сторінку не знайдено ----------
# Спрацьовує, коли адреси немає (напр. /abcd) або first_or_404 нічого не знайшов
@app.errorhandler(404)
def not_found_error(error):
    # Друге значення (404) — код відповіді, щоб браузер знав, що це помилка
    return render_template('404.html'), 404


# ---------- Помилка 500: щось зламалося всередині сервера ----------
@app.errorhandler(500)
def internal_error(error):
    # Якщо помилка була в базі — "відкочуємо" незавершені зміни,
    # щоб база повернулася в нормальний стан
    db.session.rollback()
    return render_template('500.html'), 500