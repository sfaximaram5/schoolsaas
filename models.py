from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

CURRENT_YEAR = 2026            # année scolaire 2026-2027
YEARS = [2023, 2024, 2025, 2026]

ROLE_LABELS = {
    'superadmin': 'Super administrateur',
    'admin': "Administrateur de l'établissement",
    'directeur': 'Directeur',
    'enseignant': 'Enseignant',
    'comptable': 'Comptable',
    'parent': 'Parent',
    'eleve': 'Élève',
}


def ylabel(y):
    return f"{y}-{y + 1}"


class School(db.Model):
    __tablename__ = 'schools'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    city = db.Column(db.String(80))
    code = db.Column(db.String(20), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=True, index=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    school = db.relationship('School')


class Classe(db.Model):
    __tablename__ = 'classes'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    name = db.Column(db.String(60), nullable=False)
    level = db.Column(db.Integer, nullable=False)       # 1..6
    capacity = db.Column(db.Integer, default=28)
    room = db.Column(db.String(40))


class Subject(db.Model):
    __tablename__ = 'subjects'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    name = db.Column(db.String(60), nullable=False)


class Student(db.Model):
    __tablename__ = 'students'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    parent_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    classe_id = db.Column(db.Integer, db.ForeignKey('classes.id'))
    first_name = db.Column(db.String(60), nullable=False)
    last_name = db.Column(db.String(60), nullable=False)
    city = db.Column(db.String(80))
    start_year = db.Column(db.Integer, default=CURRENT_YEAR)
    leave_year = db.Column(db.Integer)                  # None = encore inscrit
    leave_reason = db.Column(db.String(120))
    user = db.relationship('User', foreign_keys=[user_id])
    parent = db.relationship('User', foreign_keys=[parent_id])
    classe = db.relationship('Classe')

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


class Teacher(db.Model):
    __tablename__ = 'teachers'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    full_name = db.Column(db.String(120), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'))
    weekly_hours = db.Column(db.Integer, default=18)
    user = db.relationship('User')
    subject = db.relationship('Subject')


class Slot(db.Model):
    __tablename__ = 'slots'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    classe_id = db.Column(db.Integer, db.ForeignKey('classes.id'), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey('teachers.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    day = db.Column(db.Integer, nullable=False)          # 0 = lundi
    hour = db.Column(db.Integer, nullable=False)         # 0..5
    room = db.Column(db.String(40))
    classe = db.relationship('Classe')
    teacher = db.relationship('Teacher')
    subject = db.relationship('Subject')


class Grade(db.Model):
    __tablename__ = 'grades'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False, index=True)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    term = db.Column(db.Integer, nullable=False)         # 1..3
    value = db.Column(db.Float, nullable=False)          # sur 20
    subject = db.relationship('Subject')


class Absence(db.Model):
    __tablename__ = 'absences'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False)
    justified = db.Column(db.Boolean, default=False)
    late = db.Column(db.Boolean, default=False)          # True = retard (pas une absence)


class Invoice(db.Model):
    __tablename__ = 'invoices'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey('students.id'), nullable=False, index=True)
    label = db.Column(db.String(60))
    due_date = db.Column(db.Date, nullable=False)
    amount = db.Column(db.Float, nullable=False)
    paid_amount = db.Column(db.Float, default=0)
    paid_date = db.Column(db.Date)
    student = db.relationship('Student')


class Expense(db.Model):
    __tablename__ = 'expenses'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    label = db.Column(db.String(80))
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, nullable=False)


class Message(db.Model):
    __tablename__ = 'messages'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    recipient_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    kind = db.Column(db.String(10), default='message')   # message | claim
    subject = db.Column(db.String(160))
    body = db.Column(db.Text)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow)
    read_at = db.Column(db.DateTime)
    sender = db.relationship('User', foreign_keys=[sender_id])
    recipient = db.relationship('User', foreign_keys=[recipient_id])


class TeacherAbsence(db.Model):
    __tablename__ = 'teacher_absences'
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey('schools.id'), nullable=False, index=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey('teachers.id'), nullable=False)
    substitute_id = db.Column(db.Integer, db.ForeignKey('teachers.id'), nullable=True)
    date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.String(120))
    teacher = db.relationship('Teacher', foreign_keys=[teacher_id])
    substitute = db.relationship('Teacher', foreign_keys=[substitute_id])
