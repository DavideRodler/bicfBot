# BICF Booker

Bot Python per prenotare automaticamente un posto da 11 ore alla Biblioteca BICF
per il giorno stesso tramite GitHub Actions alle 07:00 Europe/Rome.

## File principali

```text
booker.py                  # login CAS, lettura slot, store e confirm
run_booking.py             # entry point GitHub Actions e notifiche Telegram
requirements.txt
.github/workflows/book.yml
```

## Variabili richieste

Il workflow imposta `BIBLIO_USER=DaveRod`. Le altre variabili arrivano da
GitHub Secrets:

```text
BIBLIO_PASS
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
```

CF, nome ed email sono hardcoded in `run_booking.py` come richiesto.

Per prenotare anche un secondo account, aggiungere tutti questi secrets:

```text
BIBLIO2_USER
BIBLIO2_PASS
BIBLIO2_CF
BIBLIO2_NAME
BIBLIO2_EMAIL
```

## Verifica locale

```bash
python -m pip install -r requirements.txt
python -c "from booker import book_slot, BookingError; print('OK')"
```

## Test manuale

Da GitHub Actions si puo avviare `Book BICF` con `dry_run=true` per verificare
login CAS, lettura slot e Telegram senza creare prenotazioni.
