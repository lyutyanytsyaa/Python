import os
# Папка проєкту (E:\Projectspy\microblog)
basedir = os.path.abspath(os.path.dirname(__file__))


class Config:
    # ---------- Секретний ключ (захист форм) ----------
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'you-will-never-guess'

    # ---------- База даних: файл app.db у папці проєкту ----------
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///' + os.path.join(basedir, 'app.db')

    # ---------- НОВЕ: поштовий сервер для листів про помилки ----------
    # Усе береться зі змінних середовища; якщо MAIL_SERVER не задано — листи вимкнені
    MAIL_SERVER = os.environ.get('MAIL_SERVER')
    MAIL_PORT = int(os.environ.get('MAIL_PORT') or 25)           # порт (за замовчуванням 25)
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS') is not None     # шифрування: так/ні
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')               # логін пошти
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')               # пароль пошти
    # Кому надсилати звіти про помилки (можеш вписати свій email)
    ADMINS = ['your-email@example.com']

    # НОВЕ: скільки постів показувати на одній сторінці
    # (3 — щоб легко перевірити пагінацію; потім поставиш 25)
    POSTS_PER_PAGE = 25