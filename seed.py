import random
import unicodedata
from datetime import date, timedelta, datetime

from werkzeug.security import generate_password_hash

from models import *

FIRST_M = ['Mohamed', 'Ahmed', 'Yassine', 'Amine', 'Karim', 'Omar', 'Youssef', 'Hamza', 'Aymen', 'Mehdi',
           'Sami', 'Rayen', 'Slim', 'Wassim', 'Iheb', 'Bilel', 'Nizar', 'Anis']
FIRST_F = ['Yasmine', 'Sarra', 'Ines', 'Nour', 'Rim', 'Salma', 'Lina', 'Mariem', 'Eya', 'Fatma',
           'Amira', 'Hiba', 'Khadija', 'Aya', 'Cyrine', 'Molka', 'Dorra', 'Emna']
LAST = ['Ben Ali', 'Trabelsi', 'Gharbi', 'Jebali', 'Mansouri', 'Chebbi', 'Hamdi', 'Bouazizi', 'Karray', 'Ayari',
        'Sassi', 'Khelifi', 'Belhaj', 'Zouari', 'Dridi', 'Mejri', 'Haddad', 'Slimani', 'Ferchichi', 'Jlassi',
        'Ben Salah', 'Mrad', 'Gasmi', 'Nasri']
SUBJECTS = ['Arabe', 'Français', 'Mathématiques', 'Éveil scientifique', 'Anglais', 'Informatique']
SUBJECT_HOURS = {'Arabe': 7, 'Français': 6, 'Mathématiques': 6, 'Éveil scientifique': 4, 'Anglais': 4, 'Informatique': 3}
LEVEL_NAMES = ['1ère année', '2ème année', '3ème année', '4ème année', '5ème année', '6ème année']
TUITION = [90, 95, 100, 105, 110, 115]

DEMO_PASSWORDS = {
    'admin': 'Admin#2026', 'directeur': 'Dir#2026', 'enseignant': 'Prof#2026',
    'comptable': 'Compta#2026', 'parent': 'Parent#2026', 'eleve': 'Eleve#2026',
}
SUPERADMIN = ('superadmin', 'Super#2026')
GENERIC_PASSWORD = 'Demo#2026'

SCHOOLS = [
    dict(name='École Ibn Khaldoun', city='Sousse', code='sousse', seed=11,
         cities=['Sousse', 'Hammam Sousse', 'Akouda', 'Msaken', 'Kalaa Kebira', 'Monastir', 'Kairouan'],
         sizes=[24, 27, 30, 29, 22, 15], growth=1.0),
    dict(name='École El Farabi', city='Tunis', code='tunis', seed=22,
         cities=['Tunis', 'Ariana', 'La Marsa', 'Ben Arous', 'Manouba', 'Bardo', 'Radès'],
         sizes=[26, 25, 21, 18, 27, 24], growth=0.7),
]


def slug(txt):
    t = unicodedata.normalize('NFKD', txt).encode('ascii', 'ignore').decode()
    return ''.join(ch for ch in t.lower() if ch.isalnum())


def seed_demo():
    cache = {}
    db.session.add(User(username=SUPERADMIN[0], password_hash=generate_password_hash(SUPERADMIN[1]),
                        role='superadmin', full_name='Super Administrateur'))
    cache['generic'] = generate_password_hash(GENERIC_PASSWORD)
    for role, pw in DEMO_PASSWORDS.items():
        cache[role] = generate_password_hash(pw)
    for cfg in SCHOOLS:
        seed_school(cfg, cache)
    db.session.commit()


def seed_school(cfg, cache):
    rng = random.Random(cfg['seed'])
    today = date.today()
    school = School(name=cfg['name'], city=cfg['city'], code=cfg['code'])
    db.session.add(school)
    db.session.flush()
    sid, code = school.id, cfg['code']
    used = set()

    def uname(prefix, fullname):
        base = f"{prefix}.{slug(fullname)}.{code}"
        u, n = base, 1
        while u in used:
            n += 1
            u = f"{base}{n}"
        used.add(u)
        return u

    def mk_user(role, fullname, demo_username=None):
        if demo_username:
            used.add(demo_username)
            u = User(school_id=sid, username=demo_username, password_hash=cache[role], role=role, full_name=fullname)
        else:
            u = User(school_id=sid, username=uname(role[:4], fullname), password_hash=cache['generic'],
                     role=role, full_name=fullname)
        db.session.add(u)
        db.session.flush()
        return u

    # --- personnel de direction -------------------------------------------------
    admin = mk_user('admin', 'Samir Ben Youssef' if code == 'sousse' else 'Leila Maaloul', f'admin_{code}')
    directeur = mk_user('directeur', 'Hédi Bouzid' if code == 'sousse' else 'Nadia Chaouch', f'directeur_{code}')
    mk_user('comptable', 'Walid Cherif' if code == 'sousse' else 'Hela Zarrouk', f'comptable_{code}')

    # --- matières, classes -----------------------------------------------------------------
    subjects = {}
    for n in SUBJECTS:
        s = Subject(school_id=sid, name=n)
        db.session.add(s)
        subjects[n] = s
    classes = []
    for i, n in enumerate(LEVEL_NAMES):
        c = Classe(school_id=sid, name=n, level=i + 1, capacity=28, room=f'Salle {i + 1}')
        db.session.add(c)
        classes.append(c)
    db.session.flush()

    # --- enseignants (2 par matière) -----------------------------------------------------------
    teachers = []
    tnames = set()
    for n in SUBJECTS:
        for k in range(2):
            while True:
                fn = rng.choice(FIRST_M + FIRST_F) + ' ' + rng.choice(LAST)
                if fn not in tnames:
                    tnames.add(fn)
                    break
            demo = f'prof_{code}' if not teachers else None
            u = mk_user('enseignant', fn, demo)
            t = Teacher(school_id=sid, user_id=u.id, full_name=fn, subject_id=subjects[n].id, weekly_hours=18)
            db.session.add(t)
            teachers.append(t)
    db.session.flush()

    # --- emploi du temps (glouton, sans conflit) -----------------------------------------------
    busy_t, busy_r, slots = set(), set(), []
    by_subject = {n: [t for t in teachers if t.subject_id == subjects[n].id] for n in SUBJECTS}
    counts = {c.id: {n: 0 for n in SUBJECTS} for c in classes}
    for day in range(5):
        for hour in range(6):
            for ci, c in enumerate(classes):
                order = SUBJECTS[(day * 2 + hour + ci) % 6:] + SUBJECTS[:(day * 2 + hour + ci) % 6]
                for n in order:
                    if counts[c.id][n] >= SUBJECT_HOURS[n]:
                        continue
                    room = 'Salle informatique' if n == 'Informatique' else 'Laboratoire' if n == 'Éveil scientifique' else c.room
                    if (room, day, hour) in busy_r:
                        continue
                    tfree = [t for t in by_subject[n] if (t.id, day, hour) not in busy_t]
                    if not tfree:
                        continue
                    t = tfree[0]
                    busy_t.add((t.id, day, hour))
                    busy_r.add((room, day, hour))
                    counts[c.id][n] += 1
                    slots.append(Slot(school_id=sid, classe_id=c.id, teacher_id=t.id, subject_id=subjects[n].id,
                                      day=day, hour=hour, room=room))
                    break
    db.session.add_all(slots)
    load = {t.id: 0 for t in teachers}
    for s in slots:
        load[s.teacher_id] += 1
    for t in teachers:
        t.weekly_hours = max(8, round(load[t.id] / rng.uniform(0.75, 1.3)))

    # --- élèves et parents ----------------------------------------------------------------------
    students, parents = [], []
    profiles = {}

    def pick_profile():
        r = rng.random()
        if r < 0.10: return 'struggling'
        if r < 0.18: return 'chronic'
        if r < 0.70: return 'good'
        return 'avg'

    def new_student(level, classe, start, leave=None, reason=None):
        if parents and rng.random() < 0.18:
            parent = rng.choice(parents)
            last = parent.full_name.split(' ', 1)[1]
        else:
            last = rng.choice(LAST)
            first_p = rng.choice(FIRST_M + FIRST_F)
            parent = mk_user('parent', f'{first_p} {last}')
            parents.append(parent)
        fn = rng.choice(FIRST_M + FIRST_F)
        stu_user = mk_user('eleve', f'{fn} {last}')
        st = Student(school_id=sid, user_id=stu_user.id, parent_id=parent.id,
                     classe_id=classe.id if classe else None,
                     first_name=fn, last_name=last, city=rng.choice(cfg['cities']),
                     start_year=start, leave_year=leave, leave_reason=reason)
        db.session.add(st)
        db.session.flush()
        profiles[st.id] = pick_profile()
        students.append(st)
        return st

    for c, size in zip(classes, cfg['sizes']):
        for _ in range(size):
            if c.level == 1:
                k = 0
            else:
                k = 0 if rng.random() < 0.12 else rng.randint(1, c.level - 1)
            new_student(c.level, c, max(2023, CURRENT_YEAR - k))
    reasons = ['Déménagement', 'Changement d\'école', 'Difficultés financières', 'Abandon', 'Déménagement']
    for _ in range(int(22 * cfg['growth']) + 6):
        ly = rng.choice([2024, 2025, 2026, 2026])
        sy = rng.randint(2023, ly - 1)
        new_student(rng.randint(1, 6), None, sy, ly, rng.choice(reasons))
    # démo : parent et élève liés
    demo_student = next(s for s in students if s.classe_id == classes[2].id)
    demo_student.user.username = f'eleve_{code}'
    demo_student.user.password_hash = cache['eleve']
    demo_student.parent.username = f'parent_{code}'
    demo_student.parent.password_hash = cache['parent']
    profiles[demo_student.id] = 'avg'

    def active(st, y):
        return st.start_year <= y and (st.leave_year is None or st.leave_year > y)

    # --- notes ---------------------------------------------------------------------------------
    grades = []
    for st in students:
        ability = rng.gauss(13.2, 2.0)
        prof = profiles[st.id]
        if prof == 'struggling': ability -= 3.8
        if prof == 'good': ability += 1.2
        for (y, term) in [(2025, 1), (2025, 2), (2025, 3), (2026, 1)]:
            if not active(st, y):
                continue
            shift = 0
            if y == 2026 and prof == 'struggling': shift = -2.2
            if y == 2026 and prof == 'chronic': shift = -1.5
            for n, sub in subjects.items():
                eff = {'Mathématiques': -0.6, 'Anglais': 0.4, 'Informatique': 0.8}.get(n, 0)
                v = max(2, min(20, ability + shift + eff + rng.gauss(0, 1.6)))
                grades.append(Grade(school_id=sid, student_id=st.id, subject_id=sub.id, year=y, term=term,
                                    value=round(v * 2) / 2))
    db.session.add_all(grades)

    # --- absences et retards ---------------------------------------------------------------------
    absences = []
    d = date(2025, 9, 15)
    p_abs = {'good': 0.008, 'avg': 0.02, 'struggling': 0.04, 'chronic': 0.075}
    while d <= today:
        if d.weekday() < 5 and d.month not in (7, 8) and not (d.month == 6 and d.day > 15):
            y = d.year if d.month >= 9 else d.year - 1
            for st in students:
                if not active(st, y):
                    continue
                prof = profiles[st.id]
                r = rng.random()
                if r < p_abs[prof]:
                    absences.append(Absence(school_id=sid, student_id=st.id, date=d,
                                            justified=rng.random() < (0.25 if prof == 'chronic' else 0.6)))
                elif r < p_abs[prof] + 0.01:
                    absences.append(Absence(school_id=sid, student_id=st.id, date=d, late=True, justified=False))
        d += timedelta(days=1)
    db.session.add_all(absences)

    # --- factures ---------------------------------------------------------------------------
    months = [(2026, m) for m in range(9, 13)] + [(2027, m) for m in range(1, 7)]
    late_payers = {st.id for st in students if rng.random() < 0.13}
    invoices = []
    for st in students:
        if not active(st, CURRENT_YEAR):
            continue
        lvl = st.classe.level if st.classe else 1
        for (y, m) in months:
            due = date(y, m, 5)
            amount = TUITION[lvl - 1]
            inv = Invoice(school_id=sid, student_id=st.id, label=f'Scolarité {due.strftime("%m/%Y")}',
                          due_date=due, amount=amount, paid_amount=0)
            if due <= today:
                p = 0.35 if st.id in late_payers else 0.985
                if rng.random() < p:
                    inv.paid_amount = amount if rng.random() > 0.03 else amount / 2
                    pd = due + timedelta(days=rng.randint(0, 12))
                    inv.paid_date = min(pd, today)
            invoices.append(inv)
    db.session.add_all(invoices)

    # --- dépenses --------------------------------------------------------------------------------
    for (y, m) in months:
        dd = date(y, m, 28)
        if dd <= today + timedelta(days=7):
            db.session.add(Expense(school_id=sid, label='Salaires', amount=len(teachers) * 1100 + 3 * 1400, date=dd))
            db.session.add(Expense(school_id=sid, label='Fonctionnement', amount=rng.randint(1800, 2600), date=dd))

    # --- messages et réclamations ----------------------------------------------------------------
    nonreaders = {p.id for p in parents if rng.random() < 0.15}
    subjects_msg = ['Réunion parents-professeurs', 'Rappel de paiement de la scolarité', 'Calendrier des examens du 1er trimestre']
    for i, sj in enumerate(subjects_msg):
        sent = datetime.utcnow() - timedelta(days=40 - i * 12)
        for p in parents:
            read = None
            if p.id not in nonreaders and rng.random() < 0.7:
                read = sent + timedelta(hours=rng.randint(1, 60))
            db.session.add(Message(school_id=sid, sender_id=directeur.id, recipient_id=p.id, kind='message',
                                   subject=sj, body="Chers parents, veuillez consulter l'information ci-dessous. Merci de votre collaboration.",
                                   sent_at=sent, read_at=read))
    claims = ["Demande de rendez-vous avec l'enseignant", "Erreur sur la facture de novembre", "Problème de transport scolaire",
              "Demande de justificatif d'inscription", "Question sur les devoirs de mathématiques", "Réclamation sur une note"]
    for i, sj in enumerate(claims):
        p = rng.choice(parents)
        sent = datetime.utcnow() - timedelta(days=rng.randint(1, 20))
        db.session.add(Message(school_id=sid, sender_id=p.id, recipient_id=directeur.id, kind='claim',
                               subject=sj, body="Bonjour, je vous contacte au sujet de cette demande. Cordialement.",
                               sent_at=sent, read_at=sent + timedelta(days=1) if i % 2 == 0 else None))

    # --- absences d'enseignants et remplacements --------------------------------------------------
    for _ in range(7):
        t = rng.choice(teachers)
        same = [x for x in teachers if x.id != t.id and x.subject_id == t.subject_id]
        d0 = today - timedelta(days=rng.randint(2, 60))
        while d0.weekday() >= 5:
            d0 -= timedelta(days=1)
        db.session.add(TeacherAbsence(school_id=sid, teacher_id=t.id,
                                      substitute_id=rng.choice(same).id if same and rng.random() < 0.7 else None,
                                      date=d0, reason=rng.choice(['Maladie', 'Formation', 'Raison personnelle'])))
    db.session.flush()
