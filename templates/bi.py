import math
from collections import defaultdict, Counter
from datetime import date, timedelta

from models import *

DASHBOARDS = [
    ('general', 'Vue générale'),
    ('finance', 'Financier'),
    ('pedagogy', 'Pédagogique'),
    ('absences', 'Absences & retards'),
    ('teachers', 'Enseignants'),
    ('resources', 'Emplois du temps & salles'),
    ('enrollment', 'Inscriptions & fidélisation'),
    ('communication', 'Communication parents'),
    ('risks', 'Détection des risques (EWS)'),
    ('strategy', 'Stratégique & prévisions'),
]

MONTHS_FR = ['Janv', 'Févr', 'Mars', 'Avr', 'Mai', 'Juin', 'Juil', 'Août', 'Sept', 'Oct', 'Nov', 'Déc']
SCHOOL_MONTHS = [(CURRENT_YEAR, m) for m in range(9, 13)] + [(CURRENT_YEAR + 1, m) for m in range(1, 7)]
DAYS = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi']
HOURS = ['08:00', '09:00', '10:00', '11:00', '14:00', '15:00']


def avg(l):
    return sum(l) / len(l) if l else None


def r1(x):
    return None if x is None else round(x, 1)


def pct(a, b):
    return round(100 * a / b, 1) if b else 0.0


def lin_forecast(ys, n_ahead=1):
    n = len(ys)
    if n == 0:
        return [0] * n_ahead
    if n == 1:
        return [ys[0]] * n_ahead
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    a = my - b * mx
    return [max(0, a + b * (n + i)) for i in range(n_ahead)]


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def chart(cid, kind, title, labels, datasets):
    return dict(id=cid, kind=kind, title=title, labels=labels,
                datasets=[dict(label=l, data=d, **({'dash': True} if dash else {})) for l, d, dash in
                          [(x[0], x[1], x[2] if len(x) > 2 else False) for x in datasets]])


def table(title, headers, rows, empty='Aucune donnée.'):
    return dict(title=title, headers=headers, rows=rows, empty=empty)


class Ctx:
    def __init__(self, sid):
        self.sid = sid
        self.today = date.today()
        self.school = db.session.get(School, sid)
        q = lambda M: M.query.filter_by(school_id=sid)
        self.classes = q(Classe).order_by(Classe.level, Classe.name).all()
        self.cmap = {c.id: c for c in self.classes}
        self.students = q(Student).all()
        self.active = [s for s in self.students if s.leave_year is None]
        self.teachers = q(Teacher).all()
        self.subjects = q(Subject).all()
        self.smap = {s.id: s for s in self.subjects}
        self.slots = q(Slot).all()
        self.grades = q(Grade).all()
        self.absences = q(Absence).all()
        self.invoices = q(Invoice).all()
        self.expenses = q(Expense).all()
        self.messages = q(Message).all()
        self.tabs = q(TeacherAbsence).all()
        self.year_start = date(CURRENT_YEAR, 9, 1)

    def active_in(self, y):
        return [s for s in self.students if s.start_year <= y and (s.leave_year is None or s.leave_year > y)]

    def school_days(self, start=None):
        start = start or date(CURRENT_YEAR, 9, 15)
        n, d = 0, start
        while d <= self.today:
            if d.weekday() < 5 and d.month not in (7, 8):
                n += 1
            d += timedelta(days=1)
        return max(n, 1)


def student_stats(c):
    marks = defaultdict(lambda: defaultdict(list))
    for g in c.grades:
        marks[g.student_id][(g.year, g.term)].append(g.value)
    absn = defaultdict(lambda: [0, 0, 0])
    for a in c.absences:
        if a.date < c.year_start:
            continue
        i = 2 if a.late else (1 if a.justified else 0)
        absn[a.student_id][i] += 1
    over = defaultdict(lambda: [0.0, 0])
    for inv in c.invoices:
        if inv.due_date <= c.today and (inv.paid_amount or 0) < inv.amount - 0.01:
            over[inv.student_id][0] += inv.amount - (inv.paid_amount or 0)
            over[inv.student_id][1] += 1
    out = []
    for s in c.active:
        now = avg(marks[s.id].get((CURRENT_YEAR, 1), []))
        prev = avg(marks[s.id].get((CURRENT_YEAR - 1, 3), []))
        drop = (prev - now) if (now is not None and prev is not None) else 0
        unj, jus, late = absn[s.id]
        oa, on = over[s.id]
        score, reasons = 0, []
        if now is not None and now < 10:
            score += 3; reasons.append(f'Moyenne {now:.1f}/20')
        elif now is not None and now < 12:
            score += 1
        if drop >= 2:
            score += 2; reasons.append(f'Baisse de {drop:.1f} pts')
        if unj >= 5:
            score += 2; reasons.append(f'{unj} absences non justifiées')
        elif unj >= 3:
            score += 1
        if on >= 2:
            score += 2; reasons.append(f'{on} mensualités impayées')
        elif on == 1:
            score += 1
        level = 'Élevé' if score >= 5 else 'Moyen' if score >= 3 else 'Faible'
        out.append(dict(s=s, now=now, prev=prev, drop=drop, unj=unj, jus=jus, late=late, over_amt=oa, over_n=on,
                        score=score, level=level, reasons=reasons,
                        fail=(now is not None and (now < 10 or (now < 12 and drop >= 2))),
                        dropout=(unj >= 6 or (on >= 2 and unj >= 3)),
                        unpaid=(on >= 2)))
    return out


# ------------------------------------------------------------------------------------------------
def dash_general(c):
    levels = Counter(s.classe.level for s in c.active if s.classe)
    per_class = Counter(s.classe_id for s in c.active)
    cap_total = sum(k.capacity for k in c.classes)
    alerts = []
    for k in c.classes:
        n, r = per_class[k.id], pct(per_class[k.id], k.capacity)
        if r > 100:
            alerts.append(('danger', f'{k.name} surchargée : {n} élèves pour {k.capacity} places ({r}%)'))
        elif r < 60:
            alerts.append(('warn', f'{k.name} sous-remplie : {n} élèves pour {k.capacity} places ({r}%)'))
    return dict(
        title='Vue générale de l\'établissement',
        kpis=[('Élèves inscrits', len(c.active), ''), ('Enseignants', len(c.teachers), ''), ('Classes', len(c.classes), ''),
              ('Taux d\'occupation', f'{pct(len(c.active), cap_total)} %', 'warn' if len(c.active) > cap_total else '')],
        alerts=alerts,
        charts=[
            chart('c1', 'bar', 'Élèves par niveau', [f'{l}ère/ème année' for l in sorted(levels)], [('Élèves', [levels[l] for l in sorted(levels)])]),
            chart('c2', 'bar', 'Effectif actuel vs capacité d\'accueil', [k.name for k in c.classes],
                  [('Effectif', [per_class[k.id] for k in c.classes]), ('Capacité', [k.capacity for k in c.classes])]),
            chart('c3', 'line', 'Évolution des inscriptions', [ylabel(y) for y in YEARS],
                  [('Élèves inscrits', [len(c.active_in(y)) for y in YEARS])]),
        ],
        tables=[table('Répartition par classe', ['Classe', 'Effectif', 'Capacité', 'Taux'],
                      [[k.name, per_class[k.id], k.capacity, f'{pct(per_class[k.id], k.capacity)} %'] for k in c.classes])])


def dash_finance(c):
    due_now = [i for i in c.invoices if i.due_date <= c.today]
    expected = sum(i.amount for i in c.invoices)
    collected = sum(i.paid_amount or 0 for i in c.invoices)
    due_amt = sum(i.amount for i in due_now)
    rate = collected / due_amt if due_amt else 1
    by_par = defaultdict(lambda: [0.0, 0, ''])
    smap = {s.id: s for s in c.students}
    for i in due_now:
        rest = i.amount - (i.paid_amount or 0)
        if rest > 0.01:
            st = smap[i.student_id]
            key = st.parent_id
            by_par[key][0] += rest
            by_par[key][1] += 1
            by_par[key][2] = f'{st.parent.full_name} ({st.full_name})'
    late_rows = sorted(by_par.values(), key=lambda x: -x[0])[:15]
    exp_m, col_m, fc_m = [], [], []
    labels = [f'{MONTHS_FR[m - 1]} {str(y)[2:]}' for y, m in SCHOOL_MONTHS]
    for (y, m) in SCHOOL_MONTHS:
        e = sum(i.amount for i in c.invoices if (i.due_date.year, i.due_date.month) == (y, m))
        col = sum(i.paid_amount or 0 for i in c.invoices if i.paid_date and (i.paid_date.year, i.paid_date.month) == (y, m))
        past = date(y, m, 28) < c.today
        exp_m.append(round(e))
        col_m.append(round(col) if past or (y, m) == (c.today.year, c.today.month) else None)
        fc_m.append(None if past else round(e * rate))
    return dict(
        title='Gestion financière',
        kpis=[('Frais attendus (année)', f'{expected:,.0f} TND'.replace(',', ' '), ''),
              ('Encaissé', f'{collected:,.0f} TND'.replace(',', ' '), 'ok'),
              ('Reste à payer', f'{expected - collected:,.0f} TND'.replace(',', ' '), 'warn'),
              ('Taux de recouvrement', f'{rate * 100:.1f} %', 'danger' if rate < 0.8 else 'ok')],
        alerts=[('warn', f'Taux de recouvrement des échéances passées : {rate * 100:.1f} % — relancer les {len(by_par)} familles en retard.')] if rate < 0.9 else [],
        charts=[chart('c1', 'bar', 'Évolution mensuelle des recettes (TND)', labels,
                      [('Attendu', exp_m), ('Encaissé', col_m)]),
                chart('c2', 'line', 'Prévision des recettes (taux de recouvrement constant)', labels,
                      [('Encaissé', col_m), ('Prévision', fc_m, True)])],
        tables=[table('Parents en retard de paiement (top 15)', ['Parent (élève)', 'Mensualités impayées', 'Montant dû (TND)'],
                      [[r[2], r[1], f'{r[0]:.0f}'] for r in late_rows], 'Aucun retard de paiement.')])


def dash_pedagogy(c):
    st = student_stats(c)
    now = [x for x in st if x['now'] is not None]
    marks = defaultdict(list)
    cur = [g for g in c.grades if g.year == CURRENT_YEAR and g.term == 1]
    by_cls, by_lvl, by_sub = defaultdict(list), defaultdict(list), defaultdict(list)
    smap = {s.id: s for s in c.students}
    for g in cur:
        s = smap.get(g.student_id)
        if s and s.leave_year is None and s.classe:
            by_cls[s.classe.name].append(g.value)
            by_lvl[s.classe.level].append(g.value)
            by_sub[c.smap[g.subject_id].name].append(g.value)
    terms = [(2025, 1), (2025, 2), (2025, 3), (2026, 1)]
    evo = []
    for t in terms:
        v = [g.value for g in c.grades if (g.year, g.term) == t]
        evo.append(r1(avg(v)))
    ranking = sorted(by_sub.items(), key=lambda kv: -avg(kv[1]))
    struggling = sorted([x for x in now if x['now'] < 10 or x['drop'] >= 2], key=lambda x: x['now'])[:20]
    n_pass = sum(1 for x in now if x['now'] >= 10)
    return dict(
        title='Performance pédagogique (1er trimestre 2026-2027)',
        kpis=[('Moyenne générale', f'{avg([x["now"] for x in now]):.2f}/20' if now else '-', ''),
              ('Taux de réussite', f'{pct(n_pass, len(now))} %', 'ok'), ('Taux d\'échec', f'{pct(len(now) - n_pass, len(now))} %', 'danger'),
              ('Élèves à accompagner', len([x for x in now if x['now'] < 10 or x['drop'] >= 2]), 'warn')],
        alerts=[],
        charts=[chart('c1', 'bar', 'Moyenne par classe', list(by_cls), [('Moyenne /20', [r1(avg(v)) for v in by_cls.values()])]),
                chart('c2', 'bar', 'Moyenne par niveau', [f'Niveau {l}' for l in sorted(by_lvl)], [('Moyenne /20', [r1(avg(by_lvl[l])) for l in sorted(by_lvl)])]),
                chart('c3', 'hbar', 'Classement des matières', [k for k, _ in ranking], [('Moyenne /20', [r1(avg(v)) for _, v in ranking])]),
                chart('c4', 'line', 'Évolution de la moyenne entre trimestres', ['T1 25-26', 'T2 25-26', 'T3 25-26', 'T1 26-27'], [('Moyenne /20', evo)])],
        tables=[table('Élèves nécessitant un accompagnement pédagogique', ['Élève', 'Classe', 'Moyenne T1', 'Évolution vs T3 précédent'],
                      [[x['s'].full_name, x['s'].classe.name if x['s'].classe else '-', f'{x["now"]:.1f}',
                        f'-{x["drop"]:.1f}' if x['drop'] > 0 else f'+{-x["drop"]:.1f}'] for x in struggling])])


def dash_absences(c):
    cur = [a for a in c.absences if a.date >= c.year_start and not a.late]
    lates = [a for a in c.absences if a.date >= c.year_start and a.late]
    days = c.school_days()
    per_cls = Counter()
    smap = {s.id: s for s in c.students}
    for a in cur:
        s = smap[a.student_id]
        if s.leave_year is None and s.classe_id:
            per_cls[s.classe_id] += 1
    cnt = Counter(a.student_id for a in cur if not a.justified)
    st = student_stats(c)
    xs = [x['unj'] + x['jus'] for x in st if x['now'] is not None]
    ys = [x['now'] for x in st if x['now'] is not None]
    r = pearson(xs, ys)
    rep = sorted([x for x in st if x['unj'] >= 5], key=lambda x: -x['unj'])[:20]
    cur_m, prev_m = [], []
    for (m, yo) in [(9, 0), (10, 0), (11, 0), (12, 0), (1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1)]:
        cur_m.append(sum(1 for a in c.absences if not a.late and a.date.month == m and a.date.year == CURRENT_YEAR + yo) if date(CURRENT_YEAR + yo, m, 1) <= c.today else None)
        prev_m.append(sum(1 for a in c.absences if not a.late and a.date.month == m and a.date.year == CURRENT_YEAR - 1 + yo))
    labels = [MONTHS_FR[m - 1] for m in (9, 10, 11, 12, 1, 2, 3, 4, 5, 6)]
    return dict(
        title='Absences et retards',
        kpis=[('Absences (année en cours)', len(cur), ''), ('Justifiées', sum(1 for a in cur if a.justified), 'ok'),
              ('Non justifiées', sum(1 for a in cur if not a.justified), 'danger'), ('Retards', len(lates), 'warn'),
              ('Corrélation absences / notes', f'{r:+.2f}', '')],
        alerts=[('warn', f'{len(rep)} élèves cumulent 5 absences non justifiées ou plus.')] if rep else [],
        charts=[chart('c1', 'bar', 'Taux d\'absentéisme par classe (%)', [k.name for k in c.classes],
                      [('% jours d\'absence', [round(100 * per_cls[k.id] / max(1, sum(1 for s in c.active if s.classe_id == k.id) * days), 2) for k in c.classes])]),
                chart('c2', 'doughnut', 'Justifiées vs non justifiées', ['Justifiées', 'Non justifiées'],
                      [('Absences', [sum(1 for a in cur if a.justified), sum(1 for a in cur if not a.justified)])]),
                chart('c3', 'line', 'Évolution mensuelle des absences', labels, [('2026-2027', cur_m), ('2025-2026', prev_m, True)]),
                chart('c4', 'scatter', 'Absences vs moyenne (un point = un élève)', None,
                      [('Élèves', [{'x': x, 'y': round(y, 1)} for x, y in zip(xs, ys)])])],
        tables=[table('Élèves à absences répétitives', ['Élève', 'Classe', 'Non justifiées', 'Justifiées', 'Retards'],
                      [[x['s'].full_name, x['s'].classe.name if x['s'].classe else '-', x['unj'], x['jus'], x['late']] for x in rep])])


def slot_stats(c):
    load = Counter(s.teacher_id for s in c.slots)
    return load


def dash_teachers(c):
    load = slot_stats(c)
    sub_count = Counter(c.smap[t.subject_id].name for t in c.teachers)
    by_level = Counter(c.cmap[s.classe_id].level for s in c.slots)
    by_sub_h = Counter(c.smap[s.subject_id].name for s in c.slots)
    rows, over, under = [], 0, 0
    tn = {t.id: t.full_name for t in c.teachers}
    n_abs = len(c.tabs)
    n_rep = sum(1 for a in c.tabs if a.substitute_id)
    per_abs = Counter(tn.get(a.teacher_id, '?') for a in c.tabs)
    for t in sorted(c.teachers, key=lambda t: -load[t.id]):
        h, w = load[t.id], t.weekly_hours
        if h > w * 1.05:
            st, over = 'Surcharge', over + 1
        elif h < w * 0.7:
            st, under = 'Sous-charge', under + 1
        else:
            st = 'Normal'
        rows.append([t.full_name, c.smap[t.subject_id].name, h, w, f'{pct(h, w)} %', st])
    return dict(
        title='Enseignants & ressources humaines',
        kpis=[('Enseignants', len(c.teachers), ''), ('En surcharge', over, 'danger'), ('En sous-charge', under, 'warn'),
              ('Heures hebdo planifiées', len(c.slots), ''),
              ('Absences enseignants', n_abs, 'warn' if n_abs else 'ok'),
              ('Taux de remplacement', f'{pct(n_rep, n_abs)} %' if n_abs else '-', 'ok' if n_abs == n_rep else 'danger')],
        alerts=([('danger', f'{over} enseignant(s) en surcharge horaire.')] if over else []) + ([('warn', f'{under} enseignant(s) en sous-charge.')] if under else []) + ([('warn', f"{n_abs - n_rep} absence(s) d'enseignant sans remplaçant.")] if n_abs > n_rep else []),
        charts=[chart('c1', 'bar', 'Enseignants par matière', list(sub_count), [('Enseignants', list(sub_count.values()))]),
                chart('c2', 'bar', 'Heures d\'enseignement par niveau', [f'Niveau {l}' for l in sorted(by_level)], [('Heures/semaine', [by_level[l] for l in sorted(by_level)])]),
                chart('c3', 'doughnut', 'Répartition des heures par matière', list(by_sub_h), [('Heures', list(by_sub_h.values()))]),
                chart('c4', 'bar', 'Charge horaire vs contrat', [t.full_name for t in c.teachers],
                      [('Charge planifiée', [load[t.id] for t in c.teachers]), ('Heures contractuelles', [t.weekly_hours for t in c.teachers])]),
                chart('c5', 'bar', 'Absences par enseignant', list(per_abs), [('Absences', list(per_abs.values()))])],
        tables=[table('Charge horaire par enseignant', ['Enseignant', 'Matière', 'Heures planifiées', 'Contrat', 'Charge', 'Statut'], rows),
                table('Suivi des absences et des remplacements', ['Date', 'Enseignant absent', 'Motif', 'Remplaçant'],
                      [[a.date.strftime('%d/%m/%Y'), tn.get(a.teacher_id, '?'), a.reason or '-', tn.get(a.substitute_id, '?') if a.substitute_id else 'Non remplacé'] for a in sorted(c.tabs, key=lambda a: a.date, reverse=True)],
                      'Aucune absence enregistrée.')])


def detect_conflicts(c):
    conf = []
    seen_t, seen_r, seen_c = defaultdict(list), defaultdict(list), defaultdict(list)
    for s in c.slots:
        seen_t[(s.teacher_id, s.day, s.hour)].append(s)
        seen_r[(s.room, s.day, s.hour)].append(s)
        seen_c[(s.classe_id, s.day, s.hour)].append(s)
    tn = {t.id: t.full_name for t in c.teachers}
    for (t, d, h), l in seen_t.items():
        if len(l) > 1:
            conf.append(['Enseignant', tn[t], f'{DAYS[d]} {HOURS[h]}', ', '.join(c.cmap[x.classe_id].name for x in l)])
    for (r, d, h), l in seen_r.items():
        if len(l) > 1:
            conf.append(['Salle', r, f'{DAYS[d]} {HOURS[h]}', ', '.join(c.cmap[x.classe_id].name for x in l)])
    for (k, d, h), l in seen_c.items():
        if len(l) > 1:
            conf.append(['Classe', c.cmap[k].name, f'{DAYS[d]} {HOURS[h]}', 'double programmation'])
    return conf


def dash_resources(c):
    total = 5 * len(HOURS)
    rooms = Counter(s.room for s in c.slots)
    occ = sorted(rooms.items(), key=lambda kv: -kv[1])
    conf = detect_conflicts(c)
    under = [(r, n) for r, n in occ if n / total < 0.65]
    per_day = Counter(s.day for s in c.slots)
    load = slot_stats(c)
    return dict(
        title='Emplois du temps & utilisation des ressources',
        kpis=[('Salles utilisées', len(rooms), ''), ('Occupation moyenne', f'{pct(sum(rooms.values()), total * max(1, len(rooms)))} %', ''),
              ('Conflits d\'horaires', len(conf), 'danger' if conf else 'ok'), ('Salles sous-utilisées', len(under), 'warn' if under else 'ok')],
        alerts=[('danger', f'{len(conf)} conflit(s) d\'horaire détecté(s).')] if conf else [('ok', 'Aucun conflit d\'horaire détecté.')],
        charts=[chart('c1', 'bar', 'Taux d\'occupation des salles (%)', [r for r, _ in occ], [('% des créneaux', [pct(n, total) for _, n in occ])]),
                chart('c2', 'bar', 'Équilibre de la semaine (créneaux par jour)', DAYS, [('Créneaux', [per_day[i] for i in range(5)])]),
                chart('c3', 'bar', 'Répartition des heures par enseignant', [t.full_name for t in c.teachers], [('Heures', [load[t.id] for t in c.teachers])])],
        tables=[table('Conflits détectés', ['Type', 'Ressource', 'Créneau', 'Détail'], conf, 'Aucun conflit.'),
                table('Salles sous-utilisées (< 65 %)', ['Salle', 'Créneaux', 'Occupation'], [[r, n, f'{pct(n, total)} %'] for r, n in under], 'Aucune.')])


def dash_enrollment(c):
    new, re, left, active = [], [], [], []
    for y in YEARS:
        a = c.active_in(y)
        prev = {s.id for s in c.active_in(y - 1)}
        active.append(len(a))
        new.append(sum(1 for s in a if s.id not in prev))
        re.append(sum(1 for s in a if s.id in prev))
        left.append(sum(1 for s in c.students if s.leave_year == y))
    renew = [pct(re[i], active[i - 1]) if i > 0 else None for i in range(len(YEARS))]
    fc = lin_forecast(active, 1)[0]
    cities = Counter(s.city for s in c.active)
    reasons = Counter(s.leave_reason for s in c.students if s.leave_year)
    labels = [ylabel(y) for y in YEARS]
    return dict(
        title='Inscriptions & fidélisation',
        kpis=[('Nouvelles inscriptions (26-27)', new[-1], ''), ('Réinscriptions', re[-1], ''),
              ('Taux de renouvellement', f'{renew[-1]} %', 'ok' if renew[-1] and renew[-1] > 85 else 'warn'),
              ('Départs / abandons (cumul)', sum(left), 'danger'), ('Prévision 2027-2028', round(fc), '')],
        alerts=[],
        charts=[chart('c1', 'bar', 'Nouvelles inscriptions, réinscriptions, départs', labels, [('Nouveaux', new), ('Réinscrits', re), ('Départs', left)]),
                chart('c2', 'line', 'Effectif et prévision', labels + [ylabel(CURRENT_YEAR + 1)], [('Effectif', active + [None]), ('Prévision', [None] * (len(active) - 1) + [active[-1], round(fc)], True)]),
                chart('c3', 'doughnut', 'Origine géographique', list(cities), [('Élèves', list(cities.values()))]),
                chart('c4', 'bar', 'Motifs de départ', list(reasons), [('Élèves', list(reasons.values()))])],
        tables=[table('Synthèse par année', ['Année', 'Effectif', 'Nouveaux', 'Réinscrits', 'Départs', 'Renouvellement'],
                      [[labels[i], active[i], new[i], re[i], left[i], f'{renew[i]} %' if renew[i] is not None else '-'] for i in range(len(YEARS))])])


def dash_communication(c):
    parents = {s.parent_id for s in c.active}
    sent = [m for m in c.messages if m.kind == 'message']
    claims = [m for m in c.messages if m.kind == 'claim']
    read = sum(1 for m in sent if m.read_at)
    per_parent = defaultdict(lambda: [0, 0])
    for m in sent:
        per_parent[m.recipient_id][0] += 1
        per_parent[m.recipient_id][1] += 1 if m.read_at else 0
    never = [p for p in parents if per_parent[p][0] and per_parent[p][1] == 0]
    st = student_stats(c)
    pmap = {u.id: u for u in User.query.filter(User.id.in_(list(parents))).all()} if parents else {}
    follow = [x for x in st if x['level'] != 'Faible' and x['s'].parent_id in never]
    subj = Counter(m.subject for m in sent)
    sj_read = {k: pct(sum(1 for m in sent if m.subject == k and m.read_at), v) for k, v in subj.items()}
    return dict(
        title='Communication avec les parents',
        kpis=[('Messages envoyés', len(sent), ''), ('Taux de lecture', f'{pct(read, len(sent))} %', 'ok' if pct(read, len(sent)) > 60 else 'warn'),
              ('Parents n\'ayant rien lu', len(never), 'danger'), ('Réclamations ouvertes', sum(1 for m in claims if not m.read_at), 'warn')],
        alerts=[('warn', f'{len(follow)} élèves à risque ont des parents qui ne consultent aucun message : renforcer le suivi.')] if follow else [],
        charts=[chart('c1', 'bar', 'Taux de lecture par message (%)', list(sj_read), [('% lu', list(sj_read.values()))]),
                chart('c2', 'doughnut', 'Réclamations traitées / ouvertes', ['Traitées', 'Ouvertes'],
                      [('Réclamations', [sum(1 for m in claims if m.read_at), sum(1 for m in claims if not m.read_at)])])],
        tables=[table('Réclamations des parents', ['Date', 'Parent', 'Objet', 'Statut'],
                      [[m.sent_at.strftime('%d/%m/%Y'), m.sender.full_name, m.subject, 'Traitée' if m.read_at else 'Ouverte'] for m in sorted(claims, key=lambda m: m.sent_at, reverse=True)]),
                table('Élèves à risque dont les parents ne lisent pas les messages', ['Élève', 'Classe', 'Niveau de risque', 'Parent'],
                      [[x['s'].full_name, x['s'].classe.name if x['s'].classe else '-', x['level'], x['s'].parent.full_name] for x in follow], 'Aucun cas.')])


def dash_risks(c):
    st = student_stats(c)
    high = sorted([x for x in st if x['level'] == 'Élevé'], key=lambda x: -x['score'])
    med = [x for x in st if x['level'] == 'Moyen']
    both = [x for x in st if x['unj'] >= 3 and x['drop'] >= 1.5]
    per_cls = Counter(x['s'].classe.name for x in st if x['level'] == 'Élevé' and x['s'].classe)
    alerts = [('danger', f'{x["s"].full_name} ({x["s"].classe.name}) : ' + ' · '.join(x['reasons'])) for x in high[:6]]
    return dict(
        title='Early Warning System — détection des risques',
        kpis=[('Risque d\'échec', sum(1 for x in st if x['fail']), 'danger'), ('Risque d\'abandon', sum(1 for x in st if x['dropout']), 'danger'),
              ('Risque d\'impayés', sum(1 for x in st if x['unpaid']), 'warn'), ('Absences + baisse de notes', len(both), 'warn')],
        alerts=alerts,
        charts=[chart('c1', 'doughnut', 'Répartition des niveaux de risque', ['Faible', 'Moyen', 'Élevé'],
                      [('Élèves', [sum(1 for x in st if x['level'] == 'Faible'), len(med), len(high)])]),
                chart('c2', 'bar', 'Élèves à risque élevé par classe', [k.name for k in c.classes], [('Élèves', [per_cls[k.name] for k in c.classes])])],
        tables=[table('Élèves à risque élevé — intervention précoce recommandée', ['Élève', 'Classe', 'Score', 'Motifs'],
                      [[x['s'].full_name, x['s'].classe.name if x['s'].classe else '-', x['score'], ' · '.join(x['reasons'])] for x in high], 'Aucun élève à risque élevé.'),
                table('Absences répétées ET baisse des résultats', ['Élève', 'Classe', 'Abs. non just.', 'Baisse'],
                      [[x['s'].full_name, x['s'].classe.name if x['s'].classe else '-', x['unj'], f'-{x["drop"]:.1f}'] for x in both], 'Aucun cas.')])


def dash_strategy(c):
    active = [len(c.active_in(y)) for y in YEARS]
    fc = lin_forecast(active, 2)
    nxt = round(fc[0])
    avg_fee = (sum(i.amount for i in c.invoices) / max(1, len(c.active)))
    avg_hours = avg([t.weekly_hours for t in c.teachers]) or 18
    scen = []
    for lab, f in [('Pessimiste (-5 %)', 0.95), ('Tendance', 1.0), ('Optimiste (+8 %)', 1.08)]:
        n = round(nxt * f)
        nb_cls = math.ceil(n / 25)
        h = nb_cls * 30
        scen.append([lab, n, nb_cls, math.ceil(h / avg_hours), nb_cls, f'{n * avg_fee:,.0f}'.replace(',', ' ')])
    exp = defaultdict(float)
    for e in c.expenses:
        exp[(e.date.year, e.date.month)] += e.amount
    labels = [f'{MONTHS_FR[m - 1]} {str(y)[2:]}' for y, m in SCHOOL_MONTHS]
    rec = [round(sum(i.paid_amount or 0 for i in c.invoices if i.paid_date and (i.paid_date.year, i.paid_date.month) == ym)) for ym in SCHOOL_MONTHS]
    exps = [round(exp[ym]) if exp[ym] else None for ym in SCHOOL_MONTHS]
    last = max([i for i, v in enumerate(exps) if v] or [0])
    mean_exp = avg([v for v in exps if v]) or 0
    exp_fc = [None if i <= last else round(mean_exp) for i in range(len(SCHOOL_MONTHS))]
    st = student_stats(c)
    # comparaison des années
    g25 = avg([g.value for g in c.grades if g.year == 2025])
    g26 = avg([g.value for g in c.grades if g.year == 2026])
    # recommandations
    per_class = Counter(s.classe_id for s in c.active)
    rec_txt = []
    over = [k for k in c.classes if per_class[k.id] > k.capacity]
    if over:
        rec_txt.append(('danger', f'Ouvrir une section ou rééquilibrer les effectifs : {", ".join(k.name for k in over)} dépassent leur capacité.'))
    due = [i for i in c.invoices if i.due_date <= c.today]
    rate = sum(i.paid_amount or 0 for i in due) / max(1, sum(i.amount for i in due))
    if rate < 0.9:
        rec_txt.append(('warn', f'Lancer une campagne de recouvrement : taux actuel {rate * 100:.1f} % (objectif ≥ 90 %).'))
    high = [x for x in st if x['level'] == 'Élevé']
    if high:
        rec_txt.append(('warn', f'Mettre en place un accompagnement pour {len(high)} élèves à risque élevé (voir Early Warning System).'))
    load = slot_stats(c)
    ov = [t for t in c.teachers if load[t.id] > t.weekly_hours * 1.05]
    if ov:
        rec_txt.append(('warn', f'Rééquilibrer la charge de {len(ov)} enseignant(s) en surcharge ou recruter un renfort.'))
    if fc[0] > active[-1]:
        rec_txt.append(('ok', f'Effectifs prévus en hausse ({active[-1]} → {nxt}) : anticiper salles et recrutements.'))
    else:
        rec_txt.append(('warn', f'Effectifs prévus en baisse ({active[-1]} → {nxt}) : renforcer la fidélisation et la communication.'))
    return dict(
        title='Aide à la décision & prévisions',
        kpis=[('Élèves prévus 2027-2028', nxt, ''), ('Prévision 2028-2029', round(fc[1]), ''),
              ('Moyenne 25-26 → 26-27', f'{g25:.1f} → {g26:.1f}' if g25 and g26 else '-', ''),
              ('Frais moyens / élève', f'{avg_fee:.0f} TND', '')],
        alerts=rec_txt,
        charts=[chart('c1', 'line', 'Prévision des effectifs', [ylabel(y) for y in YEARS] + [ylabel(CURRENT_YEAR + 1), ylabel(CURRENT_YEAR + 2)],
                      [('Réel', active + [None, None]), ('Prévision', [None] * (len(active) - 1) + [active[-1], nxt, round(fc[1])], True)]),
                chart('c2', 'line', 'Recettes et dépenses (TND)', labels, [('Recettes', rec), ('Dépenses', exps), ('Dépenses prévues', exp_fc, True)])],
        tables=[table('Simulation de scénarios d\'effectifs (année prochaine)', ['Scénario', 'Élèves', 'Classes', 'Enseignants nécessaires', 'Salles', 'Recettes estimées (TND)'], scen),
                table('Comparaison entre années scolaires', ['Indicateur', '2025-2026', '2026-2027'],
                      [['Élèves inscrits', active[-2], active[-1]], ['Moyenne générale /20', r1(g25), r1(g26)]])])


BUILDERS = dict(general=dash_general, finance=dash_finance, pedagogy=dash_pedagogy, absences=dash_absences,
                teachers=dash_teachers, resources=dash_resources, enrollment=dash_enrollment,
                communication=dash_communication, risks=dash_risks, strategy=dash_strategy)


def build(name, sid):
    return BUILDERS[name](Ctx(sid))
