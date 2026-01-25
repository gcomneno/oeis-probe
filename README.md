# OEIS Probe (oeis-probe)

Tool CLI Python per riconoscere **sequenze di interi** archiviate su **OEIS** (Online Encyclopedia of Integer Sequences), con:
- ricerca **online** via OEIS JSON API (`&fmt=json`)
- ricerca **offline** (opzionale) via dump `stripped(.gz)` + `names(.gz)`
- **cache SQLite** per evitare query ripetute (e per non far bannare la scimmia 🐒)

> Uso tipico: “oracolo esterno” da laboratorio per validare sequenze generate da algoritmi, regressioni, e riconoscimento rapido di pattern noti.

---

## Perché è utile

OEIS è una miniera, ma la ricerca manuale diventa presto lenta e “fragile” quando stai sperimentando sequenze, varianti e prefissi.

`oeis-probe` nasce per tre cose pratiche:

- **Identificare velocemente** una sequenza (o una famiglia di cugini stretti) partendo da pochi termini.
- **Disambiguare** quando ci sono troppi match perfetti (`score=1.00`), preferendo match che partono prima (`--rank prefer-early`) oppure allungando la query oltre il punto di divergenza.
- **Fare debugging** di sequenze “corrotte” o mutate: con `--relax-online` il tool recupera quasi-hit anche quando OEIS non restituisce risultati per la query completa, e con `--explain-top` ti dice *dove* hai rotto la sequenza rispetto al miglior candidato.

È pensato come strumento da laboratorio: rapido, CLI-first, e abbastanza spietato da dirti “qui hai sbagliato” senza farti perdere mezz’ora sul sito.

---

## Caratteristiche

- **Probe online**: `oeis-probe "1,2,3,..."` (OEIS JSON).
- **Fetch**: `oeis-probe fetch A000045` (JSON completo OEIS).
- **Ranking**:
  - `--rank strict` (default): ordina per `score` e `match_len`
  - `--rank prefer-early`: a parità di score/match_len preferisce match che partono prima (`at` più piccolo)
- **Modalità “laboratorio sporco”**:
  - `--relax-online`: se la query completa non produce risultati, riprova accorciando il prefisso
  - `--min-match-len N`: filtra hit deboli (utile per “quasi-hit”)
  - `--explain-top`: spiega dove la query diverge dal miglior candidato
- **Output**:
  - tabella leggibile (A-number, score, match, at, nome)
  - `--json-out file.json` per pipeline/script
- **Offline** (opzionale): `--offline-stripped` + `--offline-names` con merge risultati.

---

## Install

Ambiente consigliato (sviluppo / laboratorio):

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

---

## Quick start

### 1) Probe online (base)
```bash
oeis-probe "1,2,3,6,11,23,47,106"
```

### 2) Ranking “più umano” (preferisci match che partono da at=0)
```bash
oeis-probe "0,1,1,2,3,5,8,13,21,34,55,89,144" --max-hits 5 --rank prefer-early
```

### 3) “Quasi-hit” quando hai un termine sbagliato (relax + explain)
```bash
oeis-probe "0,1,3,6,2,7,13,20,12,21,11,99,10,23,9,24,8,25"   --max-hits 5 --rank prefer-early   --relax-online --min-match-len 10   --explain-top
```

### 4) Salva output in JSON
```bash
oeis-probe "2,3,5,7,11,13,17,19,23,29,31,37" --max-hits 5 --json-out oeis_hits.json
```

### 5) Fetch per A-number (JSON completo)
```bash
oeis-probe fetch A000045
```

---

## Offline mode (stripped / names)

Scarica i dump (aggiornati frequentemente da OEIS):

```bash
wget -O stripped.gz https://oeis.org/stripped.gz
wget -O names.gz    https://oeis.org/names.gz
```

Poi:

```bash
oeis-probe "1,2,3,6,11,23,47,106"   --offline-stripped ./stripped.gz   --offline-names ./names.gz
```

Nota: questo repo **NON** include i dump OEIS. Se li usi/distribuisci, devi rispettare
**CC BY-SA 4.0** + termini/EULA OEIS (attribution e condizioni).

---

## 🧪 Esempi d’uso (laboratorio)

> Nota: il tool valuta la qualità del match cercando la **miglior corrispondenza consecutiva** (`match_len`)
> dentro i termini OEIS e calcola uno **score** in [0..1].

### 1) Fibonacci “pulita” (match perfetto)
```bash
oeis-probe "0,1,1,2,3,5,8,13,21,34,55,89,144" --max-hits 5
```

### 2) Disambiguazione vera: “aggiungi un termine oltre la divergenza”
```bash
oeis-probe "0,1,1,2,3,5,8,13,21,34,55,89,144,233,377" --max-hits 5 --rank prefer-early
```

### 3) Recamán (match perfetto) + “parenti stretti”
```bash
oeis-probe "0,1,3,6,2,7,13,20,12,21,11,22,10,23,9,24,8,25" --max-hits 5 --rank prefer-early
```

### 4) Recamán mutata (un termine sbagliato): recupero quasi-hit
```bash
oeis-probe "0,1,3,6,2,7,13,20,12,21,11,22,10,23,9,24,8,26"   --max-hits 5 --rank prefer-early   --relax-online --min-match-len 10
```

### 5) Van Eck (esempio “non banale”)
```bash
oeis-probe "0,0,1,0,2,0,2,2,1,6,0,5,0,2,6,5" --max-hits 5 --rank prefer-early
```

### 6) Look-and-say (termini “grossi”)
```bash
oeis-probe "1,11,21,1211,111221,312211,13112221" --max-hits 5 --rank prefer-early
```

---

## Troubleshooting

### “No hits.”
Non significa per forza “sequenza sconosciuta”.
Cause tipiche:

- **Hai un termine sbagliato / rumoroso**: prova `--relax-online` e imposta una soglia con `--min-match-len`.
  Esempio:
  ```bash
  oeis-probe "..." --relax-online --min-match-len 10
  ```
- **Query troppo lunga e “rigida” per il search online**: `--relax-online` accorcia automaticamente la query finché OEIS risponde.
- **Stai cercando una variante che coincide solo su un prefisso**: allunga la query oltre la divergenza (il “termine killer” risolve).

### Lookup online fallisce (timeout / OEIS giù / rete ballerina)
- Aumenta timeout:
  ```bash
  oeis-probe "..." --timeout 20
  ```
- Oppure lavora offline (se hai `stripped(.gz)`):
  ```bash
  oeis-probe "..." --no-online --offline-stripped /path/to/stripped.gz
  ```

### Risultati “troppo uguali” (tanti score=1.00)
È normale: molte sequenze OEIS condividono prefissi lunghi.
- Usa `--rank prefer-early` per preferire match con `at` più piccolo.
- Oppure disambigua aggiungendo termini oltre il punto di divergenza.

### Cache: risultati vecchi o vuoi “pulire”
Il tool usa una cache SQLite locale per evitare richieste ripetute.
- Default: `~/.cache/oeis_probe/oeis_cache.sqlite`
- Override:
  ```bash
  oeis-probe "..." --cache-db /tmp/oeis_cache.sqlite
  ```
- TTL (giorni):
  ```bash
  oeis-probe "..." --cache-ttl-days 7
  ```
- Reset “brutale”: elimina il file cache.

### CI rosso (GitHub Actions) ma “in locale funziona”
Quando la CI fallisce spesso è lint/format (Ruff) prima dei test:
```bash
ruff check .
ruff format .
pytest -q
```

---

## Respectful usage

- usa pochi hit e la cache (default ok)
- non fare spam di query automatiche senza backoff
- per batch/ricerche pesanti, **offline consigliato**

---

## License

- Codice: MIT (vedi `LICENSE`)
- Dati OEIS: licenze e termini sul sito OEIS
