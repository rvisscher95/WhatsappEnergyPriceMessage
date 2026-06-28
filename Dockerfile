# =============================================================================
# Dockerfile – WhatsApp Energy Price Message
#
# Two build targets:
#   pywhatkit  (default) – lightweight image, no Chrome
#   selenium             – includes Chromium for headless WhatsApp Web
# =============================================================================

# ---------------------------------------------------------------------------
# Base stage shared by both targets
# ---------------------------------------------------------------------------
FROM python:3.11-slim AS base

WORKDIR /app

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
        tzdata \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

ENV TZ=Europe/Amsterdam
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY src/ ./src/

# ---------------------------------------------------------------------------
# Target: pywhatkit (default – no Chrome needed)
# ---------------------------------------------------------------------------
FROM base AS pywhatkit

CMD ["python", "src/main.py", "--schedule"]

# ---------------------------------------------------------------------------
# Target: selenium (includes Chromium + ChromeDriver)
# ---------------------------------------------------------------------------
FROM base AS selenium

RUN apt-get update && apt-get install -y --no-install-recommends \
        chromium \
        chromium-driver \
        fonts-liberation \
        libatk-bridge2.0-0 \
        libatk1.0-0 \
        libcups2 \
        libdrm2 \
        libgbm1 \
        libgtk-3-0 \
        libnss3 \
        libxcomposite1 \
        libxdamage1 \
        libxfixes3 \
        libxkbcommon0 \
        libxrandr2 \
        xdg-utils \
    && rm -rf /var/lib/apt/lists/*

# Install selenium (uncomment in requirements.txt or install here)
RUN pip install --no-cache-dir selenium>=4.20.0 webdriver-manager>=4.0.1

# Chrome profile directory – mount as volume to persist WhatsApp Web session
RUN mkdir -p /app/chrome_profile
VOLUME ["/app/chrome_profile"]

ENV WHATSAPP_BACKEND=selenium
ENV SELENIUM_HEADLESS=true
ENV CHROME_PROFILE_DIR=/app/chrome_profile

CMD ["python", "src/main.py", "--schedule"]
