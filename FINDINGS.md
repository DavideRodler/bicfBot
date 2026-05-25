# BibliotecaBot Findings

Date: 2026-05-25

## Confirmed public API

Base URL:

```text
https://prenotabiblio.sba.unimi.it/portalePlanningAPI/api
```

Service constants:

```text
sede_id = 2
service_id = 50
duration_param = 25
duration_secs = 39600
target_slot = 09:00-20:00
```

Confirmed service:

```text
BICF- 1° Piano, Last Minute/1° floor, last minute
```

`GET /api/servizi/2` confirms service `50`, `numero_risorse = 150`, and
`39600` in `durate_select`.

`GET /api/cliente/biblio/formData/50` returns required fields:

```text
codice_fiscale
cognome_nome
email
```

Daily schedule:

```text
GET /api/entry/50/schedule/YYYY-MM-DD/25/39600
```

Observed response shape:

```json
{
  "schedule": {
    "2026-05-25": {
      "09:00-20:00": {
        "disponibili": 0,
        "su": 150,
        "reserved": false
      }
    }
  }
}
```

The current parser handles this shape and also accepts a list-like shape if the
SPA returns one in other cases.

## Not confirmed yet

The authenticated login POST is not confirmed.

Needed:

```text
method
URL
headers that matter
request body
response auth mechanism, such as token or cookies
```

The final booking POST/PUT is not confirmed.

Needed:

```text
method
URL
headers that matter
request body
success response
failure response for full slot or duplicate booking
exact slot identifier used by the booking call
```

Until these are known, `bibliotecabot/booker.py` raises `EndpointNotConfirmed`
from `login()` and `book_slot()`.

