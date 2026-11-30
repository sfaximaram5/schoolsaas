import os
import secrets
from collections import defaultdict
from datetime import date, datetime
from functools import wraps

from flask import (Flask, render_template, request, redirect, url_for, session, flash, abort, g)
from sqlalchemy import or_
from werkzeug.security import check_password_hash, generate_password_hash

import bi
from models import *
from seed import seed_demo, slug, SUBJECTS, TUITION

BI_ROLES = ('admin', 'directeur')
TERMS = [1, 2, 3]


def create_app():
    app = Flask(__name__, template_folder='templates/templates')
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-change-me')
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    os.makedirs(app.instance_path, exist_ok=True)
    uri = os.environ.get('DATABASE_URL') or 'sqlite:///' + os.path.join(app.instance_path, 'school.db')
    if uri.startswith('postgres://'):
        uri = uri.replace('postgres://', 'postgresql://', 1)
    app.config['SQLALCHEMY_DATABASE_URI'] = uri
    db.init_app(app)
    with app.app_context():
        db.create_all()
        if not School.query.first():
            seed_demo()

    # ------------------------------------------------------------------ sécurité / session
    @app.before_request
    def load_user():
        g.user = None
        if session.get('uid'):
            g.user = db.session.get(User, session['uid'])
        if request.method == 'POST':
            tok = session.get('csrf')
            if not tok or tok != request.form.get('csrf'):
                abort(400)

    @app.after_request
    def headers(resp):
        resp.headers['X-Content-Type-Options'] = 'nosniff'
        resp.headers['X-Frame-Options'] = 'DENY'
        return resp

    @app.context_processor
    def inject():
        if 'csrf' not in session:
            session['csrf'] = secrets.token_hex(16)
        return dict(csrf=session['csrf'], me=g.user, ROLE_LABELS=ROLE_LABELS, nav=nav_for(g.user),
                    DAYS=bi.DAYS, HOURS=bi.HOURS, ylabel=ylabel, CURRENT_YEAR=CURRENT_YEAR)

    def nav_for(u):
        if not u:
            return []
        r = u.role
        n = []
        if r == 'superadmin':
            n.append(('Établissements', url_for('schools')))
        if r in BI_ROLES:
            n.append(('--', 'Pilotage (BI)'))
            n += [(lab, url_for('dashboard', name=k)) for k, lab in bi.DASHBOARDS]
        if r == 'comptable':
            n.append(('Dashboard financier', url_for('dashboard', name='finance')))
            n.append(('Paiements', url_for('finance')))
        if r in BI_ROLES:
            n.append(('--', 'Gestion'))
            n.append(('Élèves', url_for('admin_students')))
            n.append(('Classes', url_for('admin_classes')))
            n.append(('Enseignants', url_for('admin_teachers')))
            n.append(('Comptes utilisateurs', url_for('admin_users')))
            n.append(('Paiements', url_for('finance')))
            n.append(('Emplois du temps', url_for('timetable')))
            n.append(('Gérer les emplois du temps', url_for('timetable_edit')))
            n.append(('Absences enseignants', url_for('replacements')))
            n.append(('Absences', url_for('absences_pick')))
            n.append(('Messages', url_for('messages')))
        if r == 'enseignant':
            n += [('Mon emploi du temps', url_for('timetable')), ('Saisie des notes', url_for('grades_pick')),
                  ('Absences / retards', url_for('absences_pick')), ('Messages', url_for('messages'))]
        if r in ('parent', 'eleve'):
            n += [('Mon espace', url_for('portal')), ('Emploi du temps', url_for('timetable'))]
        if r == 'parent':
            n += [('Messages', url_for('messages'))]
        if r == 'comptable':
            n += [('Messages', url_for('messages'))]
        n.append(('Mon mot de passe', url_for('change_password')))
        return n

    def need(*roles):
        def deco(f):
            @wraps(f)
            def w(*a, **k):
                if not g.user:
                    return redirect(url_for('login'))
                if roles and g.user.role not in roles:
                    abort(403)
                return f(*a, **k)
            return w
        return deco

    def sid():
        return g.user.school_id

    def of_school(model):
        return model.query.filter_by(school_id=sid())

    def get_or_404(model, id_):
        obj = of_school(model).filter_by(id=id_).first()
        if not obj:
            abort(404)
        return obj

    def make_account(role, fullname):
        school = db.session.get(School, sid())
        base = f"{role[:4]}.{slug(fullname)}.{school.code}"
        u, n = base, 1
        while User.query.filter_by(username=u).first():
            n += 1
            u = f"{base}{n}"
        pw = secrets.token_urlsafe(6)
        user = User(school_id=sid(), username=u, password_hash=generate_password_hash(pw), role=role, full_name=fullname)
        db.session.add(user)
        db.session.flush()
        return user, pw

    def make_invoices(st, school_id):
        """Crée les mensualités de scolarité (mois courant -> juin) pour un élève."""
        today = date.today()
        lvl = st.classe.level if st.classe else 1
        months = [(CURRENT_YEAR, m) for m in range(9, 13)] + [(CURRENT_YEAR + 1, m) for m in range(1, 7)]
        n = 0
        for (y, m) in months:
            due = date(y, m, 5)
            if (y, m) < (today.year, today.month):
                continue
            db.session.add(Invoice(school_id=school_id, student_id=st.id, label=f'Scolarité {due.strftime("%m/%Y")}',
                                   due_date=due, amount=TUITION[lvl - 1], paid_amount=0))
            n += 1
        return n

    # ------------------------------------------------------------------ auth
    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if request.method == 'POST':
            u = User.query.filter_by(username=request.form.get('username', '').strip()).first()
            if u and check_password_hash(u.password_hash, request.form.get('password', '')):
                session.clear()
                session['uid'] = u.id
                session['csrf'] = secrets.token_hex(16)
                return redirect(url_for('home'))
            flash('Identifiant ou mot de passe incorrect.', 'error')
        return render_template('login.html')

    @app.route('/logout', methods=['POST'])
    def logout():
        session.clear()
        return redirect(url_for('login'))

    @app.route('/')
    def home():
        if not g.user:
            return redirect(url_for('login'))
        r = g.user.role
        target = {'superadmin': 'schools', 'admin': 'dashboard', 'directeur': 'dashboard', 'comptable': 'finance',
                  'enseignant': 'timetable', 'parent': 'portal', 'eleve': 'portal'}[r]
        if target == 'dashboard':
            return redirect(url_for('dashboard', name='general'))
        return redirect(url_for(target))

    @app.route('/health')
    def health():
        return 'ok'

    # ------------------------------------------------------------------ super admin
    @app.route('/schools', methods=['GET', 'POST'])
    @need('superadmin')
    def schools():
        if request.method == 'POST':
            name, city, code = request.form['name'].strip(), request.form['city'].strip(), slug(request.form['code'])
            if not (name and code) or School.query.filter_by(code=code).first():
                flash('Nom ou code invalide / déjà utilisé.', 'error')
            else:
                s = School(name=name, city=city, code=code)
                db.session.add(s)
                db.session.flush()
                pw = secrets.token_urlsafe(6)
                uname = f'admin_{code}'
                db.session.add(User(school_id=s.id, username=uname, password_hash=generate_password_hash(pw),
                                    role='admin', full_name=f'Administrateur {name}'))
                for n in SUBJECTS:
                    db.session.add(Subject(school_id=s.id, name=n))
                db.session.commit()
                flash(f'École créée. Compte administrateur : {uname} / {pw}', 'ok')
            return redirect(url_for('schools'))
        rows = []
        for s in School.query.order_by(School.id).all():
            rows.append((s, Student.query.filter_by(school_id=s.id, leave_year=None).count(),
                         User.query.filter_by(school_id=s.id).count()))
        return render_template('schools.html', rows=rows)

    # ------------------------------------------------------------------ BI
    @app.route('/dashboard/<name>')
    @need('admin', 'directeur', 'comptable')
    def dashboard(name):
        if name not in bi.BUILDERS:
            abort(404)
        if g.user.role == 'comptable' and name != 'finance':
            abort(403)
        data = bi.build(name, sid())
        return render_template('dashboard.html', d=data, name=name)

    # ------------------------------------------------------------------ gestion (admin / directeur)
    @app.route('/admin/classes', methods=['GET', 'POST'])
    @need(*BI_ROLES)
    def admin_classes():
        if request.method == 'POST':
            try:
                db.session.add(Classe(school_id=sid(), name=request.form['name'].strip(), level=int(request.form['level']),
                                      capacity=int(request.form['capacity']), room=request.form['room'].strip()))
                db.session.commit()
                flash('Classe ajoutée.', 'ok')
            except (ValueError, KeyError):
                flash('Données invalides.', 'error')
            return redirect(url_for('admin_classes'))
        classes = of_school(Classe).order_by(Classe.level, Classe.name).all()
        counts = {c.id: of_school(Student).filter_by(classe_id=c.id, leave_year=None).count() for c in classes}
        return render_template('admin_classes.html', classes=classes, counts=counts)

    @app.route('/admin/students', methods=['GET', 'POST'])
    @need(*BI_ROLES)
    def admin_students():
        classes = of_school(Classe).order_by(Classe.level, Classe.name).all()
        if request.method == 'POST':
            fn, ln = request.form['first_name'].strip(), request.form['last_name'].strip()
            cl = of_school(Classe).filter_by(id=request.form.get('classe_id', type=int)).first()
            if not (fn and ln and cl):
                flash('Prénom, nom et classe obligatoires.', 'error')
                return redirect(url_for('admin_students'))
            creds = []
            pid = request.form.get('parent_id', type=int)
            parent = of_school(User).filter_by(id=pid, role='parent').first() if pid else None
            if not parent:
                parent, pw = make_account('parent', request.form.get('parent_name', '').strip() or f'Parent {ln}')
                creds.append(f'Parent : {parent.username} / {pw}')
            su, spw = make_account('eleve', f'{fn} {ln}')
            creds.append(f'Élève : {su.username} / {spw}')
            new_st = Student(school_id=sid(), user_id=su.id, parent_id=parent.id, classe_id=cl.id, first_name=fn,
                             last_name=ln, city=request.form.get('city', '').strip(), start_year=CURRENT_YEAR)
            db.session.add(new_st)
            db.session.flush()
            nb = make_invoices(new_st, sid())
            db.session.commit()
            flash(f'Élève inscrit ({nb} échéances de scolarité créées). Comptes créés → ' + ' | '.join(creds), 'ok')
            return redirect(url_for('admin_students'))
        q = of_school(Student).filter_by(leave_year=None)
        cid = request.args.get('classe', type=int)
        if cid:
            q = q.filter_by(classe_id=cid)
        students = q.order_by(Student.last_name, Student.first_name).all()
        parents = of_school(User).filter_by(role='parent').order_by(User.full_name).all()
        return render_template('admin_students.html', students=students, classes=classes, parents=parents, cid=cid)

    @app.route('/admin/students/<int:id_>/leave', methods=['POST'])
    @need(*BI_ROLES)
    def student_leave(id_):
        s = get_or_404(Student, id_)
        s.leave_year = CURRENT_YEAR
        s.leave_reason = request.form.get('reason', '').strip() or 'Non précisé'
        s.classe_id = None
        db.session.commit()
        flash(f'{s.full_name} marqué comme parti.', 'ok')
        return redirect(url_for('admin_students'))

    @app.route('/admin/teachers', methods=['GET', 'POST'])
    @need(*BI_ROLES)
    def admin_teachers():
        subjects = of_school(Subject).all()
        if request.method == 'POST':
            name = request.form['full_name'].strip()
            sub = of_school(Subject).filter_by(id=request.form.get('subject_id', type=int)).first()
            if not (name and sub):
                flash('Nom et matière obligatoires.', 'error')
            else:
                u, pw = make_account('enseignant', name)
                db.session.add(Teacher(school_id=sid(), user_id=u.id, full_name=name, subject_id=sub.id,
                                       weekly_hours=request.form.get('weekly_hours', 18, type=int)))
                db.session.commit()
                flash(f'Enseignant ajouté. Compte : {u.username} / {pw}', 'ok')
            return redirect(url_for('admin_teachers'))
        return render_template('admin_teachers.html', teachers=of_school(Teacher).all(), subjects=subjects)

    @app.route('/admin/users')
    @need(*BI_ROLES)
    def admin_users():
        role = request.args.get('role')
        q = of_school(User)
        if role in ROLE_LABELS:
            q = q.filter_by(role=role)
        return render_template('admin_users.html', users=q.order_by(User.role, User.full_name).limit(300).all(), role=role)

    @app.route('/admin/users/<int:id_>/reset', methods=['POST'])
    @need(*BI_ROLES)
    def reset_password(id_):
        u = get_or_404(User, id_)
        pw = secrets.token_urlsafe(6)
        u.password_hash = generate_password_hash(pw)
        db.session.commit()
        flash(f'Nouveau mot de passe temporaire pour {u.username} : {pw}', 'ok')
        return redirect(url_for('admin_users', role=request.args.get('role')))

    # ------------------------------------------------------------------ emploi du temps
    @app.route('/timetable')
    @need('admin', 'directeur', 'enseignant', 'parent', 'eleve')
    def timetable():
        r = g.user.role
        title, slots, classes_opts, sel = '', [], [], None
        if r == 'enseignant':
            t = of_school(Teacher).filter_by(user_id=g.user.id).first()
            slots = of_school(Slot).filter_by(teacher_id=t.id).all() if t else []
            title = 'Mon emploi du temps'
        else:
            if r == 'eleve':
                st = of_school(Student).filter_by(user_id=g.user.id).first()
                allowed = [st.classe_id] if st and st.classe_id else []
            elif r == 'parent':
                allowed = [s.classe_id for s in of_school(Student).filter_by(parent_id=g.user.id, leave_year=None).all() if s.classe_id]
            else:
                allowed = [c.id for c in of_school(Classe).all()]
            classes_opts = [c for c in of_school(Classe).order_by(Classe.level).all() if c.id in allowed]
            sel = request.args.get('classe', type=int)
            if sel not in allowed:
                sel = allowed[0] if allowed else None
            slots = of_school(Slot).filter_by(classe_id=sel).all() if sel else []
            title = 'Emploi du temps de la classe'
        grid = {(s.day, s.hour): s for s in slots}
        return render_template('timetable.html', title=title, grid=grid, classes_opts=classes_opts, sel=sel,
                               teacher_view=(r == 'enseignant'))

    # ------------------------------------------------------------------ notes (enseignant)
    def my_teacher():
        t = of_school(Teacher).filter_by(user_id=g.user.id).first()
        if not t:
            abort(403)
        return t

    def teacher_classes(t):
        ids = {s.classe_id for s in of_school(Slot).filter_by(teacher_id=t.id).all()}
        return [c for c in of_school(Classe).order_by(Classe.level).all() if c.id in ids]

    @app.route('/grades')
    @need('enseignant')
    def grades_pick():
        t = my_teacher()
        return render_template('pick_class.html', title='Saisie des notes', classes=teacher_classes(t),
                               endpoint='grades_entry', subject=t.subject)

    @app.route('/grades/<int:cid>', methods=['GET', 'POST'])
    @need('enseignant')
    def grades_entry(cid):
        t = my_teacher()
        classe = get_or_404(Classe, cid)
        if classe not in teacher_classes(t):
            abort(403)
        term = request.args.get('term', 1, type=int)
        if term not in TERMS:
            term = 1
        students = of_school(Student).filter_by(classe_id=cid, leave_year=None).order_by(Student.last_name).all()
        if request.method == 'POST':
            n = 0
            for s in students:
                raw = request.form.get(f'g_{s.id}', '').strip().replace(',', '.')
                if raw == '':
                    continue
                try:
                    v = float(raw)
                except ValueError:
                    continue
                if not 0 <= v <= 20:
                    continue
                gr = of_school(Grade).filter_by(student_id=s.id, subject_id=t.subject_id, year=CURRENT_YEAR, term=term).first()
                if gr:
                    gr.value = v
                else:
                    db.session.add(Grade(school_id=sid(), student_id=s.id, subject_id=t.subject_id, year=CURRENT_YEAR, term=term, value=v))
                n += 1
            db.session.commit()
            flash(f'{n} note(s) enregistrée(s).', 'ok')
            return redirect(url_for('grades_entry', cid=cid, term=term))
        existing = {gr.student_id: gr.value for gr in of_school(Grade).filter_by(subject_id=t.subject_id, year=CURRENT_YEAR, term=term).all()}
        return render_template('grades.html', classe=classe, students=students, existing=existing, term=term, subject=t.subject, terms=TERMS)

    # ------------------------------------------------------------------ absences
    @app.route('/absences')
    @need('admin', 'directeur', 'enseignant')
    def absences_pick():
        if g.user.role == 'enseignant':
            classes = teacher_classes(my_teacher())
        else:
            classes = of_school(Classe).order_by(Classe.level).all()
        return render_template('pick_class.html', title='Absences et retards', classes=classes, endpoint='absences_entry', subject=None)

    @app.route('/absences/<int:cid>', methods=['GET', 'POST'])
    @need('admin', 'directeur', 'enseignant')
    def absences_entry(cid):
        classe = get_or_404(Classe, cid)
        if g.user.role == 'enseignant' and classe not in teacher_classes(my_teacher()):
            abort(403)
        try:
            day = date.fromisoformat(request.values.get('date') or date.today().isoformat())
        except ValueError:
            day = date.today()
        students = of_school(Student).filter_by(classe_id=cid, leave_year=None).order_by(Student.last_name).all()
        if request.method == 'POST':
            for s in students:
                of_school(Absence).filter_by(student_id=s.id, date=day).delete()
                st = request.form.get(f's_{s.id}', '')
                if st in ('abs', 'late'):
                    db.session.add(Absence(school_id=sid(), student_id=s.id, date=day, late=(st == 'late'),
                                           justified=bool(request.form.get(f'j_{s.id}'))))
            db.session.commit()
            flash('Appel enregistré.', 'ok')
            return redirect(url_for('absences_entry', cid=cid, date=day.isoformat()))
        cur = {a.student_id: a for a in of_school(Absence).filter_by(date=day).all()}
        return render_template('absences.html', classe=classe, students=students, cur=cur, day=day)

    # ------------------------------------------------------------------ paiements
    @app.route('/finance')
    @need('admin', 'directeur', 'comptable')
    def finance():
        flt = request.args.get('f', 'late')
        today = date.today()
        q = of_school(Invoice).order_by(Invoice.due_date)
        invs = q.all()
        if flt == 'late':
            invs = [i for i in invs if i.due_date <= today and (i.paid_amount or 0) < i.amount - 0.01]
        elif flt == 'paid':
            invs = [i for i in invs if (i.paid_amount or 0) >= i.amount - 0.01]
        elif flt == 'upcoming':
            invs = [i for i in invs if i.due_date > today]
        search = request.args.get('q', '').strip().lower()
        if search:
            invs = [i for i in invs if search in i.student.full_name.lower()]
        students = of_school(Student).filter_by(leave_year=None).order_by(Student.last_name, Student.first_name).all()
        return render_template('finance.html', invs=invs[:200], total=len(invs), flt=flt, today=today, search=search,
                               students=students)

    @app.route('/finance/generate', methods=['POST'])
    @need('admin', 'comptable')
    def generate_invoices():
        have = {i.student_id for i in of_school(Invoice).all()}
        n = 0
        for st in of_school(Student).filter_by(leave_year=None).all():
            if st.id not in have and st.classe_id:
                make_invoices(st, sid())
                n += 1
        db.session.commit()
        flash(f'Échéances créées pour {n} élève(s) qui n\'en avaient pas.', 'ok')
        return redirect(url_for('finance', f='all'))

    @app.route('/finance/add', methods=['POST'])
    @need('admin', 'comptable')
    def add_payment():
        st = of_school(Student).filter_by(id=request.form.get('student_id', type=int)).first()
        label = request.form.get('label', '').strip() or 'Paiement'
        try:
            amount = float(request.form['amount'].replace(',', '.'))
            due = date.fromisoformat(request.form['due_date'])
            paid_now = float((request.form.get('paid_amount') or '0').replace(',', '.'))
        except (ValueError, KeyError):
            flash('Montant ou date invalide.', 'error')
            return redirect(url_for('finance'))
        if not st or amount <= 0 or paid_now < 0:
            flash('Élève ou montant invalide.', 'error')
            return redirect(url_for('finance'))
        paid_now = min(paid_now, amount)
        db.session.add(Invoice(school_id=sid(), student_id=st.id, label=label, due_date=due, amount=amount,
                               paid_amount=paid_now, paid_date=date.today() if paid_now > 0 else None))
        db.session.commit()
        flash(f'Paiement ajouté pour {st.full_name} : {amount:.0f} TND (dont {paid_now:.0f} TND déjà réglés).', 'ok')
        return redirect(url_for('finance', f='all'))

    @app.route('/finance/pay/<int:id_>', methods=['POST'])
    @need('admin', 'comptable')
    def pay(id_):
        inv = get_or_404(Invoice, id_)
        try:
            amt = float(request.form['amount'].replace(',', '.'))
        except (ValueError, KeyError):
            amt = 0
        if amt <= 0:
            flash('Montant invalide.', 'error')
        else:
            inv.paid_amount = min(inv.amount, (inv.paid_amount or 0) + amt)
            inv.paid_date = date.today()
            db.session.commit()
            flash(f'Paiement de {amt:.0f} TND enregistré pour {inv.student.full_name}.', 'ok')
        return redirect(request.referrer or url_for('finance'))

    # ------------------------------------------------------------------ messagerie
    @app.route('/messages')
    @need('admin', 'directeur', 'enseignant', 'comptable', 'parent')
    def messages():
        r = g.user.role
        inbox = Message.query.filter_by(school_id=sid(), recipient_id=g.user.id).order_by(Message.sent_at.desc()).limit(100).all()
        sent = []
        if r in ('admin', 'directeur', 'parent'):
            sent = Message.query.filter_by(school_id=sid(), sender_id=g.user.id).order_by(Message.sent_at.desc()).limit(30).all()
        return render_template('messages.html', inbox=inbox, sent=sent)

    @app.route('/messages/new', methods=['GET', 'POST'])
    @need('admin', 'directeur', 'parent')
    def message_new():
        r = g.user.role
        classes = of_school(Classe).order_by(Classe.level).all()
        if request.method == 'POST':
            subject, body = request.form['subject'].strip(), request.form['body'].strip()
            if not (subject and body):
                flash('Objet et message obligatoires.', 'error')
                return redirect(url_for('message_new'))
            if r == 'parent':
                dest = of_school(User).filter_by(role='directeur').first()
                if not dest:
                    abort(404)
                db.session.add(Message(school_id=sid(), sender_id=g.user.id, recipient_id=dest.id, kind='claim', subject=subject, body=body))
                n = 1
            else:
                cid = request.form.get('classe_id', type=int)
                q = of_school(Student).filter_by(leave_year=None)
                if cid:
                    q = q.filter_by(classe_id=cid)
                pids = {s.parent_id for s in q.all()}
                for p in pids:
                    db.session.add(Message(school_id=sid(), sender_id=g.user.id, recipient_id=p, kind='message', subject=subject, body=body))
                n = len(pids)
            db.session.commit()
            flash(f'Message envoyé ({n} destinataire(s)).', 'ok')
            return redirect(url_for('messages'))
        return render_template('message_new.html', classes=classes)

    @app.route('/messages/<int:id_>')
    @need('admin', 'directeur', 'enseignant', 'comptable', 'parent')
    def message_view(id_):
        m = get_or_404(Message, id_)
        if g.user.id not in (m.recipient_id, m.sender_id):
            abort(403)
        if m.recipient_id == g.user.id and not m.read_at:
            m.read_at = datetime.utcnow()
            db.session.commit()
        return render_template('message_view.html', m=m)

    # ------------------------------------------------------------------ portail élève / parent
    @app.route('/portal')
    @need('parent', 'eleve')
    def portal():
        if g.user.role == 'eleve':
            kids = of_school(Student).filter_by(user_id=g.user.id).all()
        else:
            kids = of_school(Student).filter_by(parent_id=g.user.id, leave_year=None).all()
        if not kids:
            return render_template('portal.html', kids=[], st=None)
        sel = request.args.get('student', type=int)
        st = next((k for k in kids if k.id == sel), kids[0])
        subjects = {s.id: s.name for s in of_school(Subject).all()}
        grid = {}
        for gr in of_school(Grade).filter_by(student_id=st.id).all():
            grid.setdefault(subjects[gr.subject_id], {})[(gr.year, gr.term)] = gr.value
        cols = [(2025, 1), (2025, 2), (2025, 3), (2026, 1)]
        avgs = {}
        for col in cols:
            v = [row[col] for row in grid.values() if col in row]
            avgs[col] = round(sum(v) / len(v), 2) if v else None
        absn = of_school(Absence).filter_by(student_id=st.id).filter(Absence.date >= date(CURRENT_YEAR, 9, 1)).order_by(Absence.date.desc()).all()
        invs = of_school(Invoice).filter_by(student_id=st.id).order_by(Invoice.due_date).all() if g.user.role == 'parent' else []
        return render_template('portal.html', kids=kids, st=st, grid=grid, cols=cols, avgs=avgs, absn=absn, invs=invs, today=date.today())

    # ------------------------------------------------------------------ mot de passe
    @app.route('/account/password', methods=['GET', 'POST'])
    @need()
    def change_password():
        if request.method == 'POST':
            cur = request.form.get('current', '')
            new = request.form.get('new', '')
            conf = request.form.get('confirm', '')
            if not check_password_hash(g.user.password_hash, cur):
                flash('Mot de passe actuel incorrect.', 'error')
            elif len(new) < 8:
                flash('Le nouveau mot de passe doit contenir au moins 8 caractères.', 'error')
            elif new != conf:
                flash('La confirmation ne correspond pas.', 'error')
            else:
                g.user.password_hash = generate_password_hash(new)
                db.session.commit()
                flash('Mot de passe modifié.', 'ok')
                return redirect(url_for('home'))
        return render_template('password.html')

    # ------------------------------------------------------------------ emplois du temps (gestion)
    @app.route('/timetable/edit')
    @need(*BI_ROLES)
    def timetable_edit():
        classes = of_school(Classe).order_by(Classe.level, Classe.name).all()
        sel = request.args.get('classe', type=int)
        classe = next((c for c in classes if c.id == sel), classes[0] if classes else None)
        slots = of_school(Slot).filter_by(classe_id=classe.id).all() if classe else []
        grid = {(s.day, s.hour): s for s in slots}
        teachers = of_school(Teacher).order_by(Teacher.full_name).all()
        return render_template('timetable_edit.html', classes=classes, classe=classe, grid=grid, teachers=teachers)

    @app.route('/timetable/add', methods=['POST'])
    @need(*BI_ROLES)
    def timetable_add():
        classe = get_or_404(Classe, request.form.get('classe_id', type=int))
        teacher = of_school(Teacher).filter_by(id=request.form.get('teacher_id', type=int)).first()
        day = request.form.get('day', type=int)
        hour = request.form.get('hour', type=int)
        room = request.form.get('room', '').strip() or classe.room or ''
        back = redirect(url_for('timetable_edit', classe=classe.id))
        if not teacher or day not in range(5) or hour not in range(6):
            flash('Données invalides.', 'error')
            return back
        q = of_school(Slot).filter_by(day=day, hour=hour)
        if q.filter_by(classe_id=classe.id).first():
            flash('Cette classe a déjà un cours sur ce créneau.', 'error')
        elif q.filter_by(teacher_id=teacher.id).first():
            flash(f'{teacher.full_name} a déjà un cours sur ce créneau.', 'error')
        elif room and q.filter_by(room=room).first():
            flash(f'La salle {room} est déjà occupée sur ce créneau.', 'error')
        else:
            db.session.add(Slot(school_id=sid(), classe_id=classe.id, teacher_id=teacher.id,
                                subject_id=teacher.subject_id, day=day, hour=hour, room=room))
            db.session.commit()
            flash('Cours ajouté.', 'ok')
        return back

    @app.route('/timetable/delete/<int:id_>', methods=['POST'])
    @need(*BI_ROLES)
    def timetable_delete(id_):
        s = get_or_404(Slot, id_)
        cid = s.classe_id
        db.session.delete(s)
        db.session.commit()
        flash('Cours supprimé.', 'ok')
        return redirect(url_for('timetable_edit', classe=cid))

    # ------------------------------------------------------------------ absences et remplacements d'enseignants
    @app.route('/replacements', methods=['GET', 'POST'])
    @need(*BI_ROLES)
    def replacements():
        teachers = of_school(Teacher).order_by(Teacher.full_name).all()
        if request.method == 'POST':
            t = of_school(Teacher).filter_by(id=request.form.get('teacher_id', type=int)).first()
            sub_id = request.form.get('substitute_id', type=int)
            sub = of_school(Teacher).filter_by(id=sub_id).first() if sub_id else None
            try:
                d = date.fromisoformat(request.form['date'])
            except (ValueError, KeyError):
                d = None
            if not t or not d or (sub and sub.id == t.id):
                flash('Données invalides.', 'error')
            else:
                db.session.add(TeacherAbsence(school_id=sid(), teacher_id=t.id, substitute_id=sub.id if sub else None,
                                              date=d, reason=request.form.get('reason', '').strip()))
                db.session.commit()
                flash('Absence enregistrée.', 'ok')
            return redirect(url_for('replacements'))
        rows = of_school(TeacherAbsence).order_by(TeacherAbsence.date.desc()).limit(100).all()
        return render_template('replacements.html', rows=rows, teachers=teachers, today=date.today())

    @app.route('/replacements/<int:id_>/assign', methods=['POST'])
    @need(*BI_ROLES)
    def replacement_assign(id_):
        a = get_or_404(TeacherAbsence, id_)
        sub = of_school(Teacher).filter_by(id=request.form.get('substitute_id', type=int)).first()
        if not sub or sub.id == a.teacher_id:
            flash('Remplaçant invalide.', 'error')
        else:
            a.substitute_id = sub.id
            db.session.commit()
            flash('Remplaçant affecté.', 'ok')
        return redirect(url_for('replacements'))

    @app.route('/replacements/<int:id_>/delete', methods=['POST'])
    @need(*BI_ROLES)
    def replacement_delete(id_):
        a = get_or_404(TeacherAbsence, id_)
        db.session.delete(a)
        db.session.commit()
        flash('Absence supprimée.', 'ok')
        return redirect(url_for('replacements'))

    # ------------------------------------------------------------------ bulletin
    TERM_OPTIONS = [(2025, 1), (2025, 2), (2025, 3), (CURRENT_YEAR, 1)]

    def appreciation(v):
        if v is None:
            return '-'
        if v >= 16:
            return 'Excellent travail'
        if v >= 14:
            return 'Très bien'
        if v >= 12:
            return 'Bien'
        if v >= 10:
            return 'Assez bien'
        if v >= 8:
            return "Insuffisant : doit fournir plus d'efforts"
        return 'Très insuffisant : un accompagnement est recommandé'

    @app.route('/bulletin/<int:id_>')
    @need('admin', 'directeur', 'parent', 'eleve')
    def bulletin(id_):
        st = get_or_404(Student, id_)
        role = g.user.role
        if (role == 'eleve' and st.user_id != g.user.id) or (role == 'parent' and st.parent_id != g.user.id):
            abort(403)
        year = request.args.get('year', CURRENT_YEAR, type=int)
        term = request.args.get('term', 1, type=int)
        if (year, term) not in TERM_OPTIONS:
            year, term = CURRENT_YEAR, 1
        subjects = of_school(Subject).order_by(Subject.id).all()
        ids = [s.id for s in of_school(Student).filter_by(classe_id=st.classe_id, leave_year=None).all()] if st.classe_id else []
        if st.id not in ids:
            ids.append(st.id)
        allg = of_school(Grade).filter(Grade.student_id.in_(ids), Grade.year == year, Grade.term == term).all()
        by_sub, by_stu, mine = defaultdict(list), defaultdict(list), {}
        for gr in allg:
            by_sub[gr.subject_id].append(gr.value)
            by_stu[gr.student_id].append(gr.value)
            if gr.student_id == st.id:
                mine[gr.subject_id] = gr.value
        rows = [(s.name, mine[s.id], round(sum(by_sub[s.id]) / len(by_sub[s.id]), 1), appreciation(mine[s.id]))
                for s in subjects if s.id in mine]
        avgs = {k: sum(v) / len(v) for k, v in by_stu.items()}
        my_avg = avgs.get(st.id)
        rank = 1 + sum(1 for v in avgs.values() if v > my_avg) if my_avg is not None else None
        class_avg = sum(avgs.values()) / len(avgs) if avgs else None
        ab = of_school(Absence).filter(Absence.student_id == st.id, Absence.date >= date(year, 9, 1),
                                       Absence.date < date(year + 1, 9, 1)).all()
        absn = (sum(1 for a in ab if not a.late and not a.justified), sum(1 for a in ab if not a.late and a.justified),
                sum(1 for a in ab if a.late))
        return render_template('bulletin.html', st=st, year=year, term=term, options=TERM_OPTIONS, rows=rows,
                               my_avg=my_avg, rank=rank, n_rank=len(avgs), class_avg=class_avg, absn=absn,
                               general=appreciation(my_avg), school=db.session.get(School, sid()))

    # ------------------------------------------------------------------ modifier / supprimer
    @app.route('/admin/students/<int:id_>/edit', methods=['GET', 'POST'])
    @need(*BI_ROLES)
    def student_edit(id_):
        s = get_or_404(Student, id_)
        classes = of_school(Classe).order_by(Classe.level, Classe.name).all()
        if request.method == 'POST':
            cl = of_school(Classe).filter_by(id=request.form.get('classe_id', type=int)).first()
            fn, ln = request.form.get('first_name', '').strip(), request.form.get('last_name', '').strip()
            if not (fn and ln and cl):
                flash('Prénom, nom et classe obligatoires.', 'error')
            else:
                s.first_name, s.last_name, s.classe_id = fn, ln, cl.id
                s.city = request.form.get('city', '').strip()
                db.session.commit()
                flash('Élève modifié.', 'ok')
                return redirect(url_for('admin_students'))
        fields = [('first_name', 'Prénom', 'text', s.first_name, None), ('last_name', 'Nom', 'text', s.last_name, None),
                  ('city', 'Ville', 'text', s.city, None),
                  ('classe_id', 'Classe', 'select', s.classe_id, [(c.id, c.name) for c in classes])]
        return render_template('edit_form.html', title=f'Modifier {s.full_name}', fields=fields,
                               action=url_for('student_edit', id_=s.id), back=url_for('admin_students'))

    @app.route('/admin/students/<int:id_>/delete', methods=['POST'])
    @need(*BI_ROLES)
    def student_delete(id_):
        s = get_or_404(Student, id_)
        school = db.session.get(School, sid())
        if s.user and s.user.username == f'eleve_{school.code}':
            flash('Compte élève de démonstration protégé (il figure dans le fichier Word des comptes).', 'error')
            return redirect(url_for('admin_students'))
        name, uid, pid = s.full_name, s.user_id, s.parent_id
        for M in (Grade, Absence, Invoice):
            of_school(M).filter_by(student_id=s.id).delete(synchronize_session=False)
        db.session.delete(s)
        db.session.flush()
        if uid:
            User.query.filter_by(school_id=sid(), id=uid).delete(synchronize_session=False)
        if pid and not of_school(Student).filter_by(parent_id=pid).first():
            of_school(Message).filter(or_(Message.sender_id == pid, Message.recipient_id == pid)).delete(synchronize_session=False)
            User.query.filter_by(school_id=sid(), id=pid, role='parent').delete(synchronize_session=False)
        db.session.commit()
        flash(f'{name} supprimé (notes, absences, factures et comptes associés).', 'ok')
        return redirect(url_for('admin_students'))

    @app.route('/admin/classes/<int:id_>/edit', methods=['GET', 'POST'])
    @need(*BI_ROLES)
    def class_edit(id_):
        c = get_or_404(Classe, id_)
        if request.method == 'POST':
            try:
                name = request.form['name'].strip()
                level = int(request.form['level'])
                cap = int(request.form['capacity'])
                if not name or level not in range(1, 7) or cap < 1:
                    raise ValueError
            except (ValueError, KeyError):
                flash('Données invalides.', 'error')
            else:
                c.name, c.level, c.capacity, c.room = name, level, cap, request.form.get('room', '').strip()
                db.session.commit()
                flash('Classe modifiée.', 'ok')
                return redirect(url_for('admin_classes'))
        fields = [('name', 'Nom', 'text', c.name, None), ('level', 'Niveau (1-6)', 'number', c.level, None),
                  ('capacity', 'Capacité', 'number', c.capacity, None), ('room', 'Salle', 'text', c.room, None)]
        return render_template('edit_form.html', title=f'Modifier {c.name}', fields=fields,
                               action=url_for('class_edit', id_=c.id), back=url_for('admin_classes'))

    @app.route('/admin/classes/<int:id_>/delete', methods=['POST'])
    @need(*BI_ROLES)
    def class_delete(id_):
        c = get_or_404(Classe, id_)
        if of_school(Student).filter_by(classe_id=c.id).first() or of_school(Slot).filter_by(classe_id=c.id).first():
            flash('Suppression impossible : la classe contient encore des élèves ou des cours.', 'error')
        else:
            db.session.delete(c)
            db.session.commit()
            flash('Classe supprimée.', 'ok')
        return redirect(url_for('admin_classes'))

    @app.route('/finance/<int:id_>/edit', methods=['GET', 'POST'])
    @need('admin', 'comptable')
    def invoice_edit(id_):
        inv = get_or_404(Invoice, id_)
        if request.method == 'POST':
            try:
                amount = float(request.form['amount'].replace(',', '.'))
                paid = float((request.form.get('paid_amount') or '0').replace(',', '.'))
                due = date.fromisoformat(request.form['due_date'])
                if amount <= 0 or paid < 0 or paid > amount:
                    raise ValueError
            except (ValueError, KeyError):
                flash('Montant, montant payé ou date invalide (le payé ne peut pas dépasser le montant).', 'error')
            else:
                inv.label = request.form.get('label', '').strip() or inv.label
                inv.amount, inv.due_date, inv.paid_amount = amount, due, paid
                inv.paid_date = None if paid == 0 else (inv.paid_date or date.today())
                db.session.commit()
                flash('Facture modifiée.', 'ok')
                return redirect(url_for('finance', f='all'))
        fields = [('label', 'Libellé', 'text', inv.label, None), ('amount', 'Montant (TND)', 'number', inv.amount, None),
                  ('due_date', 'Échéance', 'date', inv.due_date.isoformat(), None),
                  ('paid_amount', 'Déjà payé (TND)', 'number', inv.paid_amount or 0, None)]
        return render_template('edit_form.html', title=f'Modifier la facture de {inv.student.full_name}', fields=fields,
                               action=url_for('invoice_edit', id_=inv.id), back=url_for('finance', f='all'))

    @app.route('/finance/<int:id_>/delete', methods=['POST'])
    @need('admin', 'comptable')
    def invoice_delete(id_):
        inv = get_or_404(Invoice, id_)
        db.session.delete(inv)
        db.session.commit()
        flash('Facture supprimée.', 'ok')
        return redirect(url_for('finance', f='all'))

    @app.errorhandler(403)
    def e403(e):
        return render_template('error.html', code=403, msg="Accès refusé : votre rôle ne permet pas cette action."), 403

    @app.errorhandler(404)
    def e404(e):
        return render_template('error.html', code=404, msg='Page introuvable.'), 404

    @app.errorhandler(400)
    def e400(e):
        return render_template('error.html', code=400, msg='Requête invalide ou session expirée. Rechargez la page.'), 400

    return app


app = create_app()

if __name__ == '__main__':
    app.run(debug=False, host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
