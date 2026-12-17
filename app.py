from flask import Flask, request, render_template_string, redirect, send_file
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
import os, re, io, random

app = Flask(__name__)
DB = "/data/loto.db" if os.path.exists("/data") else "loto.db"
JEUX_LISTE = ["MATINALE","DIAMANT","GOLD","CASH","BOOM","BENZ","PRESTIGE","MILLION","SUPER","KADOO","KING","SAM","BINGO","DETENTE"]
JEUX_10_BOULES = ["MATINALE","DETENTE"]

def get_conn(): return sqlite3.connect(DB)
def init_db():
    conn=get_conn();c=conn.cursor()
    c.execute('CREATE TABLE IF NOT EXISTS tirages (id INTEGER PRIMARY KEY, jour TEXT, heure TEXT, jeu TEXT, haut TEXT, bas TEXT, date TEXT, numero TEXT, created TEXT, total_haut INTEGER, total_bas INTEGER)')
    conn.commit();conn.close()
init_db()

def insert_tirage(jour,heure,jeu,haut,bas,date,numero):
    th=sum(int(x) for x in haut.split('-') if x.strip().isdigit()) if haut else 0
    tb=sum(int(x) for x in bas.split('-') if x.strip().isdigit()) if bas else 0
    conn=get_conn();c=conn.cursor()
    c.execute('DELETE FROM tirages WHERE numero=? AND jeu=?',(numero,jeu))
    c.execute('INSERT INTO tirages (jour,heure,jeu,haut,bas,date,numero,created,total_haut,total_bas) VALUES (?,?,?,?,?,?,?,?,?,?)',(jour,heure,jeu,haut,bas,date,numero,datetime.now().strftime('%d/%m/%Y %H:%M'),th,tb))
    conn.commit();conn.close()

def fetch_all(jeu=None):
    conn=get_conn();c=conn.cursor()
    if jeu and jeu!='TOUS':
        c.execute('SELECT * FROM tirages WHERE jeu=? ORDER BY CAST(numero AS INTEGER) DESC, id DESC',(jeu,))
    else:
        c.execute('SELECT * FROM tirages ORDER BY CAST(numero AS INTEGER) DESC, id DESC')
    r=c.fetchall();conn.close();return r

def parse_file_pro(content, jeu_force):
    res=[]; raw_lines=content.splitlines(); merged=[]; i=0
    while i < len(raw_lines):
        l=raw_lines[i].strip()
        if not l: i+=1; continue
        if l.endswith('/') and i+1 < len(raw_lines):
            merged.append(l+' '+raw_lines[i+1].strip()); i+=2
        else:
            merged.append(l); i+=1
    for line in merged:
        if 'WIN:' not in line: continue
        line=line.replace('\ufeff','').strip()
        numero=None; date_str=""; line_sans_date=line
        m = re.search(r'^(\d+)\s+(\d{2})/(\d{2})/(\d{4})', line)
        if m:
            numero=m.group(1); dd=m.group(2); mm=m.group(3); yyyy=m.group(4)
            date_str=f"{yyyy}-{mm}-{dd}"; line_sans_date=line.replace(m.group(0),' ')
        else:
            m2 = re.search(r'^(\d+)\s+(\d{1,2})/(\d{1,2})\b', line)
            if m2:
                numero=m2.group(1); dd=m2.group(2).zfill(2); mm=m2.group(3).zfill(2)
                date_str=f"2026-{mm}-{dd}"; line_sans_date=line.replace(m2.group(0),' ')
            else:
                m3=re.search(r'(\d{4}-\d{2}-\d{2})',line)
                if m3: date_str=m3.group(1); line_sans_date=line.replace(m3.group(1),' ')
                nums_tmp=re.findall(r'\b\d+\b',line)
                if nums_tmp: numero=nums_tmp[0]
        if not numero: continue
        try:
            after_win=line_sans_date.split('WIN:')[1]
            win_part,mach_part=after_win.split('/',1) if '/' in after_win else (after_win,"")
            win_nums=[x.zfill(2) for x in re.findall(r'\d{1,2}', win_part) if x.isdigit() and 1<=int(x)<=90][:5]
            mach_nums=[x.zfill(2) for x in re.findall(r'\d{1,2}', mach_part) if x.isdigit() and 1<=int(x)<=90][:5]
            if len(win_nums)<5: continue
            haut='-'.join(win_nums)
            bas='-'.join(mach_nums) if jeu_force in JEUX_10_BOULES and len(mach_nums)>=5 else ''
            res.append(('LUNDI',"09:00",jeu_force,haut,bas,date_str,numero))
        except: continue
    return res

# ===== V22 COSTAUD - METHODE FRENO =====
# Regle bloquee :
# - GAP VRAIE = suivi_numero - precedent_numero (on compte les 2 lignes)
# - PROJECTION = on compte sur le PROCHAIN numero (1690), pas sur le dernier (1689)
#   cible_numero = prochain_numero - GAP
#   On prend le numero SUR la ligne cible, a la meme position
# - Si pas de GAP -> PLAN B : CHAUD en position, puis VOISIN, puis MIROIR
def voisins_lonato(n_int):
    n = int(n_int)
    moins = 90 if n == 1 else n - 1
    plus = 1 if n == 90 else n + 1
    return [f"{moins:02d}", f"{plus:02d}"]

def miroir_lonato(n_str):
    s = str(n_str).zfill(2)
    mir = s[::-1]
    mi = int(mir)
    if 1 <= mi <= 90 and mir != s:
        return mir
    return None

def filet_voisin(ticket):
    return [voisins_lonato(int(n))[0] for n in ticket]

def filet_miroir(ticket):
    res=[]
    for n in ticket:
        m = miroir_lonato(n)
        res.append(m if m else voisins_lonato(int(n))[1])
    return res

def get_ticket(row):
    try:
        return [x.zfill(2) for x in row[4].split('-') if x.strip().isdigit()][:5]
    except:
        return []

def moteur_v22(rows, jeu):
    # rows = DESC (dernier en haut). chrono = ASC (vieux -> recent)
    chrono = list(reversed(rows))
    if not chrono:
        return None
    last_row = chrono[-1]
    last_ticket = get_ticket(last_row)
    last_num = int(last_row[7]) if str(last_row[7]).isdigit() else len(chrono)
    prochain_num = last_num + 1

    # Index par numero pour retrouver vite une ligne cible
    by_num = {}
    for r in chrono:
        try: by_num[int(r[7])] = r
        except: pass

    # --- CHAUD par position (pour PLAN B) ---
    chaud_par_pos = []
    for p in range(5):
        c = Counter()
        for r in chrono[-50:]:
            t = get_ticket(r)
            if len(t) == 5:
                c[t[p]] += 1
        chaud_par_pos.append([n for n,_ in c.most_common(3)] if c else [])

    # --- ETAPE 1 : Cherche les MATCHS 2,3,4 identiques a meme position ---
    matchs = []  # liste de (nb_identiques, idx_match, idx_suivi)
    for i in range(len(chrono)-1):
        t = get_ticket(chrono[i])
        if len(t) != 5 or len(last_ticket) != 5:
            continue
        nb = sum(1 for p in range(5) if t[p] == last_ticket[p])
        if nb >= 2:
            # suivi = tirage juste APRES le match = i+1
            matchs.append((nb, i, i+1))
    # On garde les meilleurs d'abord : 4, puis 3, puis 2
    matchs = sorted(matchs, key=lambda x: -x[0])

    # --- ETAPE 2 : Pour chaque suivi, calcule VRAIE GAP et projette ---
    votes = [Counter() for _ in range(5)]  # votes par position
    details = []  # pour affichage
    for nb, idx_match, idx_suivi in matchs[:30]:  # max 30 matchs pour ne pas ramer
        suivi_row = chrono[idx_suivi]
        suivi_ticket = get_ticket(suivi_row)
        try: suivi_num = int(suivi_row[7])
        except: suivi_num = idx_suivi
        match_ticket = get_ticket(chrono[idx_match])
        for p in range(5):
            num_suivi = suivi_ticket[p] if p < len(suivi_ticket) else None
            if not num_suivi:
                continue
            # Cherche precedent de ce numero a meme position AVANT le suivi
            prev_num = None
            for j in range(idx_suivi-1, -1, -1):
                tj = get_ticket(chrono[j])
                if len(tj)==5 and tj[p]==num_suivi:
                    try: prev_num = int(chrono[j][7])
                    except: prev_num = j
                    break
            if prev_num is None:
                continue
            gap_vraie = suivi_num - prev_num  # compte les 2 lignes (methode FRENO)
            if gap_vraie <= 0:
                continue
            # PROJECTION sur PROCHAIN numero (1690), pas sur dernier (1689)
            cible_num = prochain_num - gap_vraie
            cible_row = by_num.get(cible_num)
            if not cible_row:
                continue
            cible_ticket = get_ticket(cible_row)
            if len(cible_ticket)!=5:
                continue
            base = cible_ticket[p]
            votes[p][base] += nb  # on pondere par nb identiques : un match 4 pese plus qu'un match 2
            if len(details) < 15:
                details.append(f"Match {nb}/5 #{chrono[idx_match][7]} -> Suivi #{suivi_num} Pos{p+1} {num_suivi} GAP {gap_vraie} -> Cible #{cible_num} = {base}")

    # --- ETAPE 3 : Choix final par position + PLAN B ---
    T1 = []
    explications = []
    for p in range(5):
        if votes[p]:
            choix, nb_votes = votes[p].most_common(1)[0]
            T1.append(choix)
            explications.append(f"Pos{p+1}: {choix} par VOTE ({nb_votes} pts)")
        else:
            # PLAN B 1 : CHAUD en position
            chaud = chaud_par_pos[p][0] if chaud_par_pos[p] else None
            if chaud:
                T1.append(chaud)
                explications.append(f"Pos{p+1}: {chaud} par CHAUD (pas de GAP)")
            else:
                # PLAN B 2 : VOISIN du dernier
                v = voisins_lonato(int(last_ticket[p]))[0] if len(last_ticket)==5 else "01"
                # PLAN B 3 : si voisin deja pris, MIROIR
                if v in T1:
                    m = miroir_lonato(last_ticket[p])
                    v = m if m else v
                T1.append(v)
                explications.append(f"Pos{p+1}: {v} par VOISIN/MIROIR (pas de GAP)")

    # T2 = Filet qui tourne : Voisin si dernier numero pair, Miroir si impair
    # Comme ca on couvre les 2 filets sur 2 jours avec 200F
    if last_num % 2 == 0:
        T2 = filet_voisin(T1)
        t2_nom = "T2 FILET VOISIN -1"
    else:
        T2 = filet_miroir(T1)
        t2_nom = "T2 FILET MIROIR"

    # Stats pour affichage
    all_nums = []
    for r in chrono:
        all_nums.extend(get_ticket(r))
    cnt = Counter(all_nums)
    paires = Counter()
    for r in chrono:
        t = get_ticket(r)
        for i in range(len(t)):
            for j in range(i+1, len(t)):
                paires[tuple(sorted([t[i], t[j]]))] += 1

    return {"T1": T1, "T2": T2, "T2_NOM": t2_nom, "LAST": last_ticket, "LAST_NUM": last_num,
            "PROCHAIN": prochain_num, "MATCHS": matchs, "DETAILS": details,
            "EXPLI": explications, "CNT": cnt.most_common(10), "PAIRES": paires.most_common(6),
            "POOL": [n for n,_ in cnt.most_common(12)]}

@app.route('/')
def home():
    total=len(fetch_all())
    btns=""
    for j in JEUX_LISTE:
        c=len(fetch_all(j))
        bg="#222" if c>0 else "#1a1a1a"
        btns+=f"<a class='btn' style='background:{bg};color:#fff;border:1px solid #333' href='/analyse?jeu={j}'>ANALYSE {j} ({c})</a>"
    html=f"""
    <html><head><meta name='viewport' content='width=device-width, initial-scale=1'>
    <style>body{{background:#000;color:#fff;font-family:Arial;padding:12px;margin:0}}.btn{{display:block;padding:14px;margin:8px 0;border-radius:12px;text-align:center;text-decoration:none;font-weight:bold;font-size:13px}}</style>
    </head><body>
    <h1 style='color:gold;text-align:center;margin-top:10px'>LOTO V22 COSTAUD</h1>
    <p style='text-align:center;color:#888'>{total} tirages - V22 Methode FRENO - VRAIE GAP sur 1690</p>
    {btns}
    <a class='btn' style='background:#25D366;color:#fff;margin-top:12px' href='/backtest?jeu=BENZ'>BACKTEST 2/5 - V22 COSTAUD</a>
    <a class='btn' style='background:#111;color:gold;border:1px solid gold' href='/historique'>📜 HISTORIQUE + IMPORT</a>
    <div style='text-align:center;margin-top:15px;font-size:10px;color:#444'>V22 - SANS GEMINI - 200F - 2 tickets - Calcul seulement</div>
    </body></html>
    """
    return html

@app.route('/analyse')
def analyse():
    jeu=request.args.get('jeu','BENZ'); rows=fetch_all(jeu)
    if not rows: return f"<html><body style='background:#000;color:#fff;padding:12px'><a href='/' style='color:gold'>⬅ ACCUEIL</a><h3>Base vide {jeu} - Importe d'abord</h3></body></html>"
    res=moteur_v22(rows, jeu)
    if not res: return "Erreur"
    chaud_html=''.join([f"<span style='display:inline-block;background:gold;color:#111;padding:5px 10px;border-radius:15px;margin:2px;font-weight:bold'>{n}({c})</span>" for n,c in res['CNT'][:10]])
    paires_html=''.join([f"<span style='display:inline-block;background:#222;border:1px solid gold;color:gold;padding:5px 8px;border-radius:12px;margin:3px;font-size:12px'>{a}-{b} ({cc}x)</span>" for (a,b),cc in res['PAIRES'][:6]])
    details_html=''.join([f"<div style='background:#111;border:1px solid #333;padding:6px;margin:3px;border-radius:6px;font-size:11px'>{d}</div>" for d in res['DETAILS'][:10]]) or "<small>Pas de match 2+ trouve - PLAN B utilise</small>"
    expli_html=''.join([f"<div style='font-size:11px;color:#ccc;padding:2px'>{e}</div>" for e in res['EXPLI']])
    filtres='<div style="display:flex;flex-wrap:wrap;gap:4px;margin:8px 0">'
    for j in JEUX_LISTE:
        active=jeu==j
        filtres+=f"<a href='/analyse?jeu={j}' style=\"background:{'gold' if active else '#222'};color:{'#111' if active else '#fff'};padding:5px 8px;border-radius:15px;text-decoration:none;font-size:10px;font-weight:bold;border:1px solid gold\">{j} ({len(fetch_all(j))})</a>"
    filtres+='</div>'
    return f"<html><body style='background:#000;color:#fff;font-family:Arial;padding:8px'><a href='/' style='color:gold'>⬅ ACCUEIL</a><h3 style='color:gold;text-align:center;border:1px solid gold;padding:8px;border-radius:10px'>V22 COSTAUD - {jeu} - {len(rows)} tirages - Dernier #{res['LAST_NUM']} -> Prochain #{res['PROCHAIN']}</h3>{filtres}<div style='background:#141414;padding:10px;border-radius:10px'><div><b>Dernier #{res['LAST_NUM']} :</b> {' - '.join(res['LAST'])}</div><div style='margin-top:8px'><b>Matchs trouves :</b> {len(res['MATCHS'])} matchs 2+ identiques a meme position</div><div style='margin-top:8px'><b>🔥 Chauds:</b><br>{chaud_html}</div><div style='margin-top:8px'><b>🔗 Paires:</b><br>{paires_html}</div><div style='margin-top:10px'><b>🔍 Details calcul VRAIE GAP (projection sur #{res['PROCHAIN']}) :</b><br>{details_html}</div><div style='margin-top:8px'><b>Explications par position :</b><br>{expli_html}</div><div style='margin-top:12px'><div style='background:gold;color:#111;padding:12px;border-radius:10px;margin:6px 0;font-weight:bold'>🎯 T1 BASE - A JOUER<br><span style='font-size:26px'>{' - '.join(res['T1'])}</span><br><small>PERM 100F - Methode GAP projetee</small></div><div style='background:#111;border:2px solid #25D366;color:#25D366;padding:12px;border-radius:10px;margin:6px 0;font-weight:bold'>{res['T2_NOM']}<br><span style='font-size:26px;color:#fff'>{' - '.join(res['T2'])}</span><br><small>PERM 100F</small></div><div style='margin-top:10px;color:gold;text-align:center'>TOTAL 200F pour viser 2500F (2/5) | POOL: {' - '.join(res['POOL'])}</div></div><div style='margin-top:15px'><a href='/backtest?jeu={jeu}' style='display:block;background:#25D366;color:#fff;padding:14px;border-radius:10px;text-align:center;text-decoration:none;font-weight:bold'>TESTER BACKTEST V22</a></div></div></body></html>"

@app.route('/backtest')
def backtest():
    jeu=request.args.get('jeu','BENZ'); rows=fetch_all(jeu)
    if len(rows)<40: return f"<html><body style='background:#000;color:#fff;padding:12px'><a href='/' style='color:gold'>ACCUEIL</a><h3>Besoin 40 tirages, tu as {len(rows)}</h3></body></html>"
    chrono=list(reversed(rows)); wins=0; wins3=0; total=len(chrono)-30
    for i in range(30, len(chrono)):
        past=chrono[:i]
        # past est ASC, moteur attend DESC -> on inverse
        past_desc=list(reversed(past))
        futur=set(get_ticket(chrono[i]))
        res=moteur_v22(past_desc, jeu)
        if not res: continue
        best=max(len(futur.intersection(set(t))) for t in [res['T1'],res['T2']])
        if best>=2: wins+=1
        if best>=3: wins3+=1
    pct=wins/total*100 if total else 0
    pct3=wins3/total*100 if total else 0
    return f"<html><body style='background:#000;color:#fff;font-family:Arial;padding:12px;text-align:center'><a href='/' style='color:gold;float:left'>⬅ ACCUEIL</a><h2 style='color:gold'>BACKTEST {jeu} V22 COSTAUD</h2><div style='font-size:56px;color:#25D366;font-weight:bold'>{pct:.1f}%</div><div>Reussite 2/5 (2500F) - 2 tickets 200F</div><div style='color:#888;margin-top:8px'>{wins}/{total}</div><div style='margin-top:15px;font-size:32px;color:gold'>{pct3:.1f}%</div><div>Reussite 3/5 (7500F)</div><div style='color:#888'>{wins3}/{total}</div><a href='/analyse?jeu={jeu}' style='display:block;background:gold;color:#111;padding:14px;border-radius:10px;margin-top:20px;text-decoration:none;font-weight:bold'>RETOUR ANALYSE</a></body></html>"

@app.route('/historique', methods=['GET','POST'])
def historique():
    jeu_filtre=request.args.get('jeu','TOUS'); msg=''
    if request.method=='POST':
        jeu_import=request.form.get('jeu_import','MATINALE'); content=None
        pasted=request.form.get('pasted_text','').strip()
        if pasted: content=pasted
        else:
            f=request.files.get('file') or request.files.get('fichier')
            if f and f.filename: content=f.read().decode('utf-8', errors='ignore')
        if content:
            novos=parse_file_pro(content, jeu_import)
            if novos:
                conn=get_conn();c=conn.cursor();c.execute('DELETE FROM tirages WHERE jeu=?',(jeu_import,));conn.commit();conn.close()
                for j,h,je,ht,bs,dt,num in novos: insert_tirage(j,h,je,ht,bs,dt,num)
                return redirect(f'/historique?jeu={jeu_import}')
    rows=fetch_all(jeu_filtre)
    def fmt(d):
        if not d: return "ANCIEN"
        try: y,m,dd=d.split('-'); return f"{dd}/{m}/{y}"
        except: return d
    options_html=""
    for j in JEUX_LISTE:
        sel = "selected" if (jeu_filtre==j or (jeu_filtre=="TOUS" and j=="MATINALE")) else ""
        options_html+=f'<option {sel}>{j}</option>'
    filtres='<div style="display:flex;flex-wrap:wrap;gap:5px;margin:10px 0">'
    for j in ["TOUS"]+JEUX_LISTE:
        cnt=len(fetch_all() if j=="TOUS" else fetch_all(j))
        active=jeu_filtre==j
        bg = "gold" if active else "#222"
        col = "#111" if active else "#fff"
        filtres+=f"<a href='/historique?jeu={j}' style=\"background:{bg};color:{col};padding:6px 10px;border-radius:20px;text-decoration:none;font-size:11px;font-weight:bold;border:1px solid gold\">{j} ({cnt})</a>"
    filtres+='</div>'
    cards=''.join([f"<div style='background:#151515;padding:8px;margin:4px 0;border-radius:8px;border-left:4px solid {'#25D366' if r[3] in JEUX_10_BOULES else 'gold'}'><b>{fmt(r[6])} {r[3]} #{r[7]}</b> {r[4]} { '/ '+r[5] if r[5] else ''}</div>" for r in rows[:400]]) or '<div style="color:#888;text-align:center">Base vide - Importe pour ce jeu</div>'
    return f"<html><body style='background:#000;color:#fff;font-family:Arial;padding:8px'><a href='/' style='color:gold'>⬅ ACCUEIL</a><h3 style='color:gold;text-align:center'>HISTORIQUE V22 - {jeu_filtre} ({len(rows)})</h3><div style='background:#111;border:2px solid gold;padding:12px;border-radius:12px'>{msg}<form method='post' enctype='multipart/form-data'><select name='jeu_import' style='width:100%;padding:12px;border-radius:8px;margin-bottom:10px;background:#222;color:#fff;border:1px solid gold'>{options_html}</select><input type='file' name='file' style='width:100%;background:#222;color:#fff;padding:10px;border-radius:6px' accept='.txt'><textarea name='pasted_text' placeholder='Colle: 170 22/10/2026 WIN: 48-84-85-34-41 / 12-34-56-78-90' style='width:100%;height:80px;background:#222;color:#fff;border:1px solid #444;border-radius:8px;padding:8px;margin-top:8px'></textarea><button style='width:100%;background:#25D366;color:#fff;padding:14px;border:none;border-radius:10px;font-weight:bold;margin-top:10px'>📥 IMPORTER V22 dans {jeu_filtre if jeu_filtre!='TOUS' else 'jeu selectionne'}</button></form><div style='display:flex;gap:6px;margin-top:12px'><a href='/export/TXT?jeu={jeu_filtre}' style='flex:1;background:gold;color:#111;padding:10px;border-radius:8px;text-align:center;text-decoration:none;font-weight:bold'>💾 BACKUP {jeu_filtre}</a><a href='/reset' onclick=\"return confirm('Effacer TOUT?')\" style='flex:1;background:#ff3333;color:#fff;padding:10px;border-radius:8px;text-align:center;text-decoration:none'>🗑️ VIDER</a></div></div>{filtres}{cards}</body></html>"

@app.route('/reset')
def reset():
    conn=get_conn();c=conn.cursor();c.execute('DELETE FROM tirages');conn.commit();conn.close()
    return redirect('/historique?jeu=TOUS')

@app.route('/export/<fmt>')
def export_file(fmt):
    jeu=request.args.get('jeu','TOUS'); rows=fetch_all(jeu)
    out=io.StringIO()
    for r in rows:
        if r[6]:
            try: y,m,d=r[6].split('-'); ds=f"{d}/{m}/{y}"
            except: ds=r[6]
        else: ds="01/01/2026"
        out.write(f"{r[7]} {ds} WIN: {r[4]} / {r[5]}\n" if r[5] else f"{r[7]} {ds} WIN: {r[4]}\n")
    mem=io.BytesIO(out.getvalue().encode('utf-8'))
    return send_file(mem, as_attachment=True, download_name=f'BACKUP_{jeu}_{len(rows)}_V22.txt', mimetype='text/plain')

if __name__=='__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
