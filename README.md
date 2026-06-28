# WhatsApp Energy Price Message

An automated Python bot that fetches tomorrow's dynamic electricity prices from
**Home Assistant**, analyses the cheapest and most expensive hours, and sends a
formatted Dutch summary to a **WhatsApp** group every day.

---

## Project structure

```
WhatsappEnergyPriceMessage/
├── src/
│   ├── ha_client.py        # Home Assistant REST API client
│   ├── analyzer.py         # Price analysis (cheapest / most expensive / avg)
│   ├── message_builder.py  # Dutch WhatsApp message formatter (+ optional AI)
│   ├── whatsapp_sender.py  # Pluggable sender backends
│   └── main.py             # Orchestrator + CLI + scheduler
├── .env.example            # Template – copy to .env and fill in values
├── requirements.txt
├── Dockerfile              # Multi-target: pywhatkit (default) + selenium
└── docker-compose.yml
```

---

## Example output message

```
⚡ *Energieprijzen morgen*
📅 28-06-2026

🟢 *Goedkoopste uren:*
  11:00 – €0.0412
  12:00 – €0.0501
  13:00 – €0.0634

🔴 *Duurste uren:*
  07:00 – €0.32
  18:00 – €0.29
  19:00 – €0.27

📊 *Gemiddeld:* €0.14/kWh
```

---

## Prerequisites

| Requirement | Details |
|---|---|
| Python | 3.10 or newer |
| Home Assistant | Running with REST API enabled |
| HA Long-lived token | Profile → Security → Long-Lived Access Tokens |
| Energy price sensor | nordpool, ENTSO-E, or a custom sensor (see below) |
| WhatsApp | Logged-in session (pywhatkit/Selenium) **or** Cloud API credentials |

---

## Quick start (local)

```bash
# 1. Clone / enter the project directory
cd WhatsappEnergyPriceMessage

# 2. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure
cp .env.example .env
# → edit .env with your HA URL, token, sensor ID and WhatsApp details

# 5. Test with a dry-run (no message is sent)
python src/main.py --dry-run

# 6. Run once (sends the message)
python src/main.py

# 7. Run as a daily scheduler (blocks, sends every day at SCHEDULE_TIME)
python src/main.py --schedule
```

---

## Configuration (.env)

| Variable | Required | Default | Description |
|---|---|---|---|
| `HOME_ASSISTANT_URL` | ✅ | – | e.g. `http://homeassistant.local:8123` |
| `HOME_ASSISTANT_TOKEN` | ✅ | – | HA Long-Lived Access Token |
| `SENSOR_ID` | ✅ | `sensor.energy_prices` | Entity ID of the price sensor |
| `WHATSAPP_GROUP_ID` | ✅ | – | Phone number or group ID |
| `WHATSAPP_BACKEND` | | `pywhatkit` | `pywhatkit` \| `selenium` \| `cloud_api` |
| `SCHEDULE_TIME` | | `18:00` | Daily send time (24 h, Amsterdam TZ) |
| `TOP_N_HOURS` | | `3` | Number of cheapest / most expensive hours |
| `USE_AI` | | `false` | Enable OpenAI message rephrasing |
| `OPENAI_API_KEY` | | – | Required when `USE_AI=true` |
| `LOG_LEVEL` | | `INFO` | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR` |

### Selenium-specific

| Variable | Default | Description |
|---|---|---|
| `CHROME_PROFILE_DIR` | `/app/chrome_profile` | Path to persistent Chrome profile |
| `WHATSAPP_GROUP_NAME` | – | Exact group name as shown in WhatsApp Web |
| `SELENIUM_HEADLESS` | `true` | Set `false` to show the browser window |

### Cloud API-specific

| Variable | Description |
|---|---|
| `WHATSAPP_API_TOKEN` | Meta system user token |
| `WHATSAPP_PHONE_ID` | Phone-number ID from Meta developer console |

---

## Home Assistant sensor compatibility

The client auto-detects three common sensor layouts:

1. **Nordpool / ENTSO-E integration** – attribute `raw_tomorrow` with
   `start` + `value` keys.
2. **Custom sensor** – attribute `prices` with `datetime` + `price` keys.
3. **State as JSON** – sensor state is a JSON-encoded list of
   `{datetime, price}` dicts.

Example minimal HA template sensor (layout 2):

```yaml
template:
  - sensor:
      - name: energy_prices
        state: "{{ states('sensor.nordpool_kwh_nl_eur_3') }}"
        attributes:
          prices: "{{ state_attr('sensor.nordpool_kwh_nl_eur_3', 'raw_tomorrow') }}"
```

---

## WhatsApp backends

### pywhatkit (default)
- Opens WhatsApp Web in a browser tab that is already logged in.
- **Not suitable for fully headless Docker** – needs a display.
- Best for: desktop / home server with a monitor.

### Selenium (recommended for Docker / Synology)
1. Build the `selenium` Docker target (see below).
2. On **first run** start the container *without* `--headless` and scan the
   QR code in the browser. The session is saved to the `chrome_profile` volume.
3. Subsequent runs are fully headless.

### WhatsApp Cloud API
- Requires a Meta developer account and approved business number.
- Does not support group messages natively; use a WhatsApp BSP for groups.
- Set `WHATSAPP_BACKEND=cloud_api` and fill `WHATSAPP_API_TOKEN` /
  `WHATSAPP_PHONE_ID`.

---

## Docker (Synology NAS)

### Build and run (pywhatkit / Cloud API backend)

```bash
docker compose up -d
```

### Build and run (Selenium backend)

```bash
docker compose --profile selenium up -d
```

### First-time WhatsApp Web login (Selenium)

Run the container interactively with headless disabled so you can scan the QR
code. After login the session is saved to the named volume `chrome_profile`.

```bash
docker run --rm -it \
  --env-file .env \
  -e SELENIUM_HEADLESS=false \
  -e WHATSAPP_BACKEND=selenium \
  -e CHROME_PROFILE_DIR=/app/chrome_profile \
  -v energy_price_chrome_profile:/app/chrome_profile \
  energy-price-bot-selenium \
  python src/main.py --dry-run
```

### Synology Container Manager (DSM 7)

1. Upload the project folder to your NAS (e.g. `/volume1/docker/energy-price`).
2. Copy `.env.example` → `.env` and edit.
3. In **Container Manager → Project**, click **Create** → select the folder.
4. DSM will pick up `docker-compose.yml` automatically.
5. For the Selenium variant add a volume binding:
   - Host path: `/volume1/docker/energy-price/chrome_profile`
   - Container path: `/app/chrome_profile`

### Cron alternative (Synology Task Scheduler)

Instead of the built-in scheduler you can run the container once per day via
Synology's **Task Scheduler**:

```bash
docker run --rm \
  --env-file /volume1/docker/energy-price/.env \
  energy_price_bot \
  python src/main.py
```

Schedule this at 18:00 in DSM → Control Panel → Task Scheduler.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `HomeAssistantError: Cannot connect` | Check `HOME_ASSISTANT_URL` and network access |
| `Sensor returned no recognisable price data` | Verify `SENSOR_ID` in HA developer tools; check that tomorrow's prices are available (usually after ~14:00) |
| `pywhatkit: browser not found` | Use Selenium or Cloud API backend for Docker |
| `Selenium: QR code appears every run` | Mount `chrome_profile` as a persistent volume |
| `Message not arriving in group` | Double-check `WHATSAPP_GROUP_ID` / `WHATSAPP_GROUP_NAME` spelling |

---

## Extending

- **New sender backend**: subclass `WhatsAppSender` in `whatsapp_sender.py` and
  register the key in `create_sender()`.
- **Different price source**: implement a new `get_tomorrow_prices()` variant in
  `ha_client.py` or add a separate fetcher module.
- **Custom message format**: edit `_build_template()` in `message_builder.py`.
