# Легкий Linux із Python
FROM python:3.15-slim

# Без .pyc, логи одразу в термінал, FLASK_APP для команд flask
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLASK_APP=microblog.py

# Окремий користувач без прав адміністратора
RUN useradd --create-home microblog
WORKDIR /home/microblog

# Спершу бібліотеки (кешується) + gunicorn — "бойовий" сервер
COPY requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt gunicorn

# Код застосунку
COPY app app
COPY migrations migrations
COPY microblog.py config.py ./

# Папки для бази й логів
RUN mkdir -p /data logs && chown -R microblog:microblog /data /home/microblog

USER microblog
EXPOSE 5000

# При старті: оновити базу, потім запустити сайт
CMD ["sh", "-c", "flask db upgrade && exec gunicorn -b :5000 --access-logfile - --error-logfile - microblog:app"]