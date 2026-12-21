#!/usr/bin/env python3
"""Motore disponibilità + prezzi della pagina ospiti (Rome Smart Sea).

Regola di Alessio (21/12/2026):
  - DISPONIBILITÀ  = solo dal calendario iCal di Kross (prenotazioni + blocchi).
  - PREZZI         = solo da PriceLabs (prezzo base del giorno).
  Sono due fonti separate: una notte è prenotabile solo se è libera nell'iCal
  E ha un prezzo PriceLabs. Se manca una delle due, la notte non si vende.

Uso:
  python3 motore/aggiorna_disponibilita.py --ics calendario.ics --prezzi prezzi.json \
          [--uscita ospiti/disponibilita.json]

  prezzi.json = {"AAAA-MM-GG": prezzo_base_intero, ...} letto da PriceLabs (sola lettura).
  Se prezzi.json manca o è vuoto, tiene i prezzi già pubblicati e aggiorna solo la disponibilità.

Esce con errore (e NON scrive niente) se l'iCal è vuoto o non valido, o se i prezzi
hanno valori mancanti/zero: meglio un dato vecchio che un dato sbagliato.
"""
import argparse, datetime as dt, json, re, sys

ROMA = dt.timezone(dt.timedelta(hours=1))  # solo per il timbro orario


def leggi_ics(testo):
    """Ritorna l'insieme delle notti occupate (date ISO) dall'iCal."""
    righe = []
    for r in testo.replace('\r\n', '\n').split('\n'):
        if r[:1] in (' ', '\t') and righe:          # righe ripiegate (RFC 5545)
            righe[-1] += r[1:]
        else:
            righe.append(r)
    if not any(r.startswith('BEGIN:VCALENDAR') for r in righe):
        raise ValueError('il file non è un calendario iCal')
    notti, ev, n_ev = set(), None, 0
    for r in righe:
        if r == 'BEGIN:VEVENT':
            ev = {}
        elif r == 'END:VEVENT' and ev is not None:
            n_ev += 1
            if ev.get('STATUS', '').upper() == 'CANCELLED':
                ev = None
                continue
            a, b = ev.get('DTSTART'), ev.get('DTEND') or ev.get('DTSTART')
            if a:
                d = a
                if b <= a:                              # evento di un giorno senza DTEND
                    b = a + dt.timedelta(days=1)
                while d < b:                            # DTEND escluso = giorno di partenza
                    notti.add(d.isoformat())
                    d += dt.timedelta(days=1)
            ev = None
        elif ev is not None and ':' in r:
            chiave, valore = r.split(':', 1)
            nome = chiave.split(';', 1)[0].upper()
            if nome in ('DTSTART', 'DTEND'):
                m = re.match(r'(\d{4})(\d{2})(\d{2})', valore.strip())
                if m:
                    ev[nome] = dt.date(*map(int, m.groups()))
            elif nome == 'STATUS':
                ev['STATUS'] = valore.strip()
    return notti, n_ev


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--ics', help='file iCal scaricato da Kross')
    p.add_argument('--vivo', help='JSON dello script Google (ok, prenotate) = stesso iCal di Kross già letto')
    p.add_argument('--prezzi')
    p.add_argument('--uscita', default='ospiti/disponibilita.json')
    p.add_argument('--giorni', type=int, default=365)
    a = p.parse_args()

    if a.vivo:
        v = json.load(open(a.vivo, encoding='utf-8'))
        if not v.get('ok') or not isinstance(v.get('prenotate'), list):
            sys.exit('ERRORE: lo script Google non ha letto l\'iCal di Kross')
        notti, n_ev = set(v['prenotate']), v.get('eventi', 0)
    elif a.ics:
        testo = open(a.ics, encoding='utf-8', errors='replace').read()
        notti, n_ev = leggi_ics(testo)
    else:
        sys.exit('ERRORE: serve --ics oppure --vivo')

    vecchio = json.load(open(a.uscita, encoding='utf-8'))
    casa = vecchio['case']['rome-smart-sea']
    oggi = dt.date.today()

    # --- prezzi: PriceLabs nuovo, altrimenti quelli già pubblicati -----------------
    prezzi = {}
    if a.prezzi:
        try:
            prezzi = {k: int(round(float(v))) for k, v in json.load(open(a.prezzi)).items()}
        except FileNotFoundError:
            prezzi = {}
    if not prezzi:
        dal = dt.date.fromisoformat(casa['dal'])
        prezzi = {(dal + dt.timedelta(days=i)).isoformat(): v for i, v in enumerate(casa['base'])}
        fonte_prezzi, data_prezzi = 'PriceLabs (lettura precedente)', vecchio.get('prezziAggiornati', vecchio.get('aggiornato'))
    else:
        fonte_prezzi, data_prezzi = 'PriceLabs (sola lettura)', oggi.isoformat()

    giorni = sorted(k for k in prezzi if k >= oggi.isoformat())
    if not giorni:
        sys.exit('ERRORE: nessun prezzo da oggi in avanti')
    # serie continua dal primo giorno: si ferma al primo buco
    base, d = [], dt.date.fromisoformat(giorni[0])
    while d.isoformat() in prezzi and len(base) < a.giorni:
        v = prezzi[d.isoformat()]
        if not v or v <= 0:
            sys.exit(f'ERRORE: prezzo mancante o zero il {d}')
        base.append(v)
        d += dt.timedelta(days=1)
    fine = d - dt.timedelta(days=1)

    prenotate = sorted(n for n in notti if giorni[0] <= n <= fine.isoformat())
    adesso = dt.datetime.now(ROMA).replace(microsecond=0).isoformat()

    nuovo = {
        'aggiornato': oggi.isoformat(),
        'disponibilitaAggiornata': adesso,
        'prezziAggiornati': data_prezzi,
        'fonte': f'Disponibilità: iCal Kross ({n_ev} eventi). Prezzi: {fonte_prezzi}.',
        'regola': vecchio['regola'],
        'case': {'rome-smart-sea': {'dal': giorni[0], 'base': base, 'prenotate': prenotate}},
    }
    with open(a.uscita, 'w', encoding='utf-8') as f:
        json.dump(nuovo, f, ensure_ascii=False)
    print(f'OK: {len(base)} giorni con prezzo ({giorni[0]} → {fine}), '
          f'{len(prenotate)} notti occupate da iCal, {n_ev} eventi letti')


if __name__ == '__main__':
    main()
