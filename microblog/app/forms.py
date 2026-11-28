from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, SubmitField, \
    TextAreaField                                  # TextAreaField — НОВЕ: багаторядкове поле
from wtforms.validators import ValidationError, DataRequired, Email, EqualTo, \
    Length                                         # Length — НОВЕ: обмеження довжини
import sqlalchemy as sa
from app import db
from app.models import User

from wtforms import StringField, PasswordField, BooleanField, SubmitField, \
    TextAreaField, DateTimeLocalField, HiddenField          # НОВЕ: поле дати-часу і приховане поле
from wtforms.validators import ValidationError, DataRequired, Email, \
    EqualTo, Length, Optional                                # НОВЕ: Optional — "можна залишити порожнім"


# ---------- Форма входу ----------
class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])   # обов'язкове
    password = PasswordField('Password', validators=[DataRequired()]) # обов'язкове, приховане
    remember_me = BooleanField('Remember Me')                         # галочка
    submit = SubmitField('Sign In')                                   # кнопка


# ---------- Форма реєстрації ----------
class RegistrationForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    email = StringField('Email', validators=[DataRequired(), Email()])        # має бути схоже на email
    password = PasswordField('Password', validators=[DataRequired()])
    password2 = PasswordField(
        'Repeat Password', validators=[DataRequired(), EqualTo('password')])  # має збігатися з password
    submit = SubmitField('Register')

    # Власна перевірка: чи не зайняте ім'я (викликається автоматично)
    def validate_username(self, username):
        user = db.session.scalar(sa.select(User).where(
            User.username == username.data))
        if user is not None:
            raise ValidationError('Please use a different username.')

    # Власна перевірка: чи не зайнятий email
    def validate_email(self, email):
        user = db.session.scalar(sa.select(User).where(
            User.email == email.data))
        if user is not None:
            raise ValidationError('Please use a different email address.')


# ---------- Форма редагування профілю ----------
class EditProfileForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    about_me = TextAreaField('About me', validators=[Length(min=0, max=140)])
    submit = SubmitField('Submit')

    # НОВЕ: при створенні форми запам'ятовуємо поточне ім'я користувача
    def __init__(self, original_username, *args, **kwargs):
        super().__init__(*args, **kwargs)        # звичайне створення форми
        self.original_username = original_username

    # НОВЕ: перевірка імені (викликається автоматично)
    def validate_username(self, username):
        # Перевіряємо базу, тільки якщо ім'я ЗМІНИЛИ
        if username.data != self.original_username:
            user = db.session.scalar(sa.select(User).where(
                User.username == username.data))
            # Хтось уже має таке ім'я → червона помилка під полем
            if user is not None:
                raise ValidationError('Please use a different username.')

# ---------- НОВЕ: порожня форма (тільки токен + кнопка) ----------
# Використовується для кнопок Follow / Unfollow
class EmptyForm(FlaskForm):
    submit = SubmitField('Submit')

# ---------- Форма поста: публікація, чернетка, відкладена публікація ----------
class PostForm(FlaskForm):
    post = TextAreaField('Say something', validators=[
        DataRequired(), Length(min=1, max=140)])

    # Коли опублікувати (необов'язково). Браузер покаже календар із годинником.
    # Користувач вводить СВІЙ місцевий час.
    publish_at = DateTimeLocalField('Publish at (optional, leave empty = now)',
                                    format='%Y-%m-%dT%H:%M',
                                    validators=[Optional()])

    # Приховане поле: різниця між UTC і місцевим часом у хвилинах.
    # Його заповнює JavaScript у браузері (див. base.html).
    tz_offset = HiddenField(default='0')

    submit = SubmitField('Publish')          # кнопка "Опублікувати"
    draft = SubmitField('Save as draft')     # кнопка "Зберегти чернетку"


# ---------- НОВЕ: запит на скидання пароля (вводимо email) ----------
class ResetPasswordRequestForm(FlaskForm):
    email = StringField('Email', validators=[DataRequired(), Email()])
    submit = SubmitField('Request Password Reset')


# ---------- НОВЕ: введення нового пароля ----------
class ResetPasswordForm(FlaskForm):
    password = PasswordField('Password', validators=[DataRequired()])
    password2 = PasswordField(
        'Repeat Password', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Request Password Reset')