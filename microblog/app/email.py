from threading import Thread                    # для фонового надсилання
from flask import render_template
from flask_mail import Message
from app import app, mail


# ---------- Надсилання у ФОНОВОМУ потоці ----------
def send_async_email(app, msg):
    # У новому потоці Flask "не знає", який застосунок активний,
    # тому вручну вмикаємо контекст застосунку (там налаштування пошти)
    with app.app_context():
        mail.send(msg)


# ---------- Загальна функція: надіслати будь-який лист ----------
def send_email(subject, sender, recipients, text_body, html_body):
    msg = Message(subject, sender=sender, recipients=recipients)
    msg.body = text_body          # звичайний текст
    msg.html = html_body          # гарна HTML-версія
    # Запускаємо надсилання у фоні, щоб сторінка не "висіла" кілька секунд
    Thread(target=send_async_email, args=(app, msg)).start()


# ---------- Лист для скидання пароля ----------
def send_password_reset_email(user):
    token = user.get_reset_password_token()      # створюємо токен
    send_email('[Microblog] Reset Your Password',
               sender=app.config['ADMINS'][0],   # від кого (перший адмін з config.py)
               recipients=[user.email],          # кому
               # Текст листа — із шаблонів, як звичайні сторінки
               text_body=render_template('email/reset_password.txt',
                                         user=user, token=token),
               html_body=render_template('email/reset_password.html',
                                         user=user, token=token))