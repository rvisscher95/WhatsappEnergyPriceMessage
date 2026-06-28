"""
whatsapp_sender.py – Pluggable WhatsApp sending interface.

Provides an abstract base class ``WhatsAppSender`` and two concrete
implementations:

1. ``PyWhatKitSender``  – Uses pywhatkit (requires a browser + logged-in
   WhatsApp Web session).  Suitable for desktop / interactive use.

2. ``SeleniumSender``   – Drives WhatsApp Web via Selenium / ChromeDriver.
   Uses the direct wa.me URL approach (same as pywhatkit) for reliability.
   Supports headless mode after first-time QR login.

3. ``WhatsAppCloudAPISender`` – Stub for the official WhatsApp Cloud API
   (Meta).  Fill in your credentials to activate.

Select the backend via the ``WHATSAPP_BACKEND`` environment variable:
  ``pywhatkit``  (default) | ``selenium`` | ``cloud_api``
"""

from __future__ import annotations

import logging
import os
import time
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------


class WhatsAppSender(ABC):
    """Interface that all sender backends must implement."""

    @abstractmethod
    def send(self, recipient: str, message: str) -> None:
        """
        Send *message* to *recipient*.

        Parameters
        ----------
        recipient :
            A phone number in international format (``+31612345678``) or a
            group ID / name depending on the backend.
        message :
            The plain-text / emoji message to send.
        """


# ---------------------------------------------------------------------------
# Backend 1: pywhatkit
# ---------------------------------------------------------------------------


class PyWhatKitSender(WhatsAppSender):
    """
    Send via pywhatkit's ``sendwhatmsg`` / ``sendwhatmsg_to_group``.

    Limitations
    -----------
    - Requires a *visible* browser window with WhatsApp Web already open
      and logged in.
    - Not suitable for fully headless Docker containers without a display.
    - pywhatkit opens a new Chrome tab and waits before sending.

    For group messages set ``WHATSAPP_GROUP_ID`` to the group's invite link
    suffix (the part after ``https://chat.whatsapp.com/``).
    """

    def __init__(
        self,
        wait_time: int = 20,
        tab_close: bool = True,
        close_time: int = 3,
    ) -> None:
        self._wait_time = wait_time
        self._tab_close = tab_close
        self._close_time = close_time

    def send(self, recipient: str, message: str) -> None:
        try:
            import pywhatkit  # noqa: PLC0415
        except ImportError as exc:
            raise RuntimeError(
                "pywhatkit is not installed. Run: pip install pywhatkit"
            ) from exc

        group_id = os.getenv("WHATSAPP_GROUP_ID", "")
        now = time.localtime()
        send_hour = now.tm_hour
        send_minute = now.tm_min + 2  # schedule 2 minutes ahead

        if send_minute >= 60:
            send_minute -= 60
            send_hour = (send_hour + 1) % 24

        if group_id:
            logger.info("Sending to WhatsApp group '%s' via pywhatkit.", group_id)
            pywhatkit.sendwhatmsg_to_group(
                group_id,
                message,
                send_hour,
                send_minute,
                wait_time=self._wait_time,
                tab_close=self._tab_close,
                close_time=self._close_time,
            )
        else:
            logger.info("Sending to WhatsApp number '%s' via pywhatkit.", recipient)
            pywhatkit.sendwhatmsg(
                recipient,
                message,
                send_hour,
                send_minute,
                wait_time=self._wait_time,
                tab_close=self._tab_close,
                close_time=self._close_time,
            )
        logger.info("pywhatkit: message queued successfully.")


# ---------------------------------------------------------------------------
# Backend 2: Selenium (headless Chrome)
# ---------------------------------------------------------------------------


class SeleniumSender(WhatsAppSender):
    """
    Send via WhatsApp Web driven by Selenium and ChromeDriver.

    Uses the direct ``https://web.whatsapp.com/send?phone=...&text=...`` URL
    approach — the same method pywhatkit uses internally — which is far more
    reliable than navigating via the search box.

    For group chats, set ``WHATSAPP_GROUP_NAME`` to the exact group name as
    shown in WhatsApp Web; the sender will search for it and open it directly.

    Setup
    -----
    1. Install ChromeDriver: ``brew install chromedriver`` (macOS).
    2. On first run set ``SELENIUM_HEADLESS=false`` and scan the QR code.
    3. After login the session is saved in ``CHROME_PROFILE_DIR``.
    4. Set ``SELENIUM_HEADLESS=true`` for all subsequent runs.

    Environment variables
    ---------------------
    ``CHROME_PROFILE_DIR``    Path to Chrome user-data directory.
    ``WHATSAPP_GROUP_NAME``   Exact group name shown in WhatsApp Web.
    ``WHATSAPP_GROUP_ID``     Phone number (+31612345678) for direct messages.
    ``SELENIUM_HEADLESS``     ``true`` (default) | ``false``.
    ``SELENIUM_QR_TIMEOUT``   Seconds to wait for login (default: 120).
    ``SELENIUM_SEND_DELAY``   Seconds to wait after opening chat (default: 4).
    """

    _MSG_SELECTORS = [
        '//div[@contenteditable="true"][@data-tab="10"]',
        '//div[@aria-label="Type a message"][@contenteditable="true"]',
        '//div[@aria-label="Typ een bericht"][@contenteditable="true"]',
        '//div[contains(@aria-label,"message")][@contenteditable="true"]',
        '//div[contains(@aria-label,"bericht")][@contenteditable="true"]',
    ]

    def __init__(self, headless: bool = True) -> None:
        self._headless = headless
        self._profile_dir = os.getenv(
            "CHROME_PROFILE_DIR",
            os.path.expanduser("~/.whatsapp_chrome_profile"),
        )
        self._qr_timeout = int(os.getenv("SELENIUM_QR_TIMEOUT", "120"))
        self._send_delay = int(os.getenv("SELENIUM_SEND_DELAY", "4"))

    def send(self, recipient: str, message: str) -> None:
        try:
            from selenium import webdriver  # noqa: PLC0415
            from selenium.webdriver.chrome.options import Options
            from selenium.webdriver.chrome.service import Service
            from selenium.webdriver.common.by import By
            from selenium.webdriver.common.keys import Keys
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.support.ui import WebDriverWait
        except ImportError as exc:
            raise RuntimeError(
                "selenium is not installed. Run: pip install selenium"
            ) from exc

        import urllib.parse  # noqa: PLC0415

        phone = os.getenv("WHATSAPP_GROUP_ID", recipient).lstrip("+")
        group_name = os.getenv("WHATSAPP_GROUP_NAME", "")

        options = Options()
        if self._headless:
            options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
        options.add_argument(f"--user-data-dir={self._profile_dir}")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)

        service = Service()
        driver = webdriver.Chrome(service=service, options=options)
        wait_login = WebDriverWait(driver, self._qr_timeout)
        wait_ui = WebDriverWait(driver, 30)

        try:
            if group_name:
                # --- Group chat: search by name ---
                logger.info("Selenium: opening WhatsApp Web for group '%s'.", group_name)
                driver.get("https://web.whatsapp.com")
                self._wait_for_login(driver, wait_login)

                # Search for the group
                search_selectors = [
                    '//div[@contenteditable="true"][@data-tab="3"]',
                    '//div[@aria-label="Search input textbox"]',
                    '//div[@aria-label="Zoeken in of nieuwe chat starten"]',
                    '//div[contains(@aria-label,"Search")][@contenteditable="true"]',
                    '//div[contains(@aria-label,"Zoek")][@contenteditable="true"]',
                ]
                search_box = self._find_any(driver, wait_ui, By.XPATH, search_selectors)
                search_box.click()
                time.sleep(0.5)
                search_box.send_keys(group_name)
                time.sleep(2)

                group_xpath = f'//span[@title="{group_name}"]'
                wait_ui.until(EC.presence_of_element_located((By.XPATH, group_xpath)))
                driver.find_element(By.XPATH, group_xpath).click()
                time.sleep(1)

            else:
                # --- Direct message: use send URL (same as pywhatkit) ---
                encoded = urllib.parse.quote(message)
                url = f"https://web.whatsapp.com/send?phone={phone}&text={encoded}"
                logger.info("Selenium: opening direct chat URL for %s.", phone)
                driver.get(url)
                self._wait_for_login(driver, wait_login)
                time.sleep(self._send_delay)

            # Find message input and send
            msg_box = self._find_any(
                driver, wait_ui, By.XPATH, self._MSG_SELECTORS,
            )

            if group_name:
                # For groups we type the message manually
                for line in message.split("\n"):
                    msg_box.send_keys(line)
                    msg_box.send_keys(Keys.SHIFT + Keys.ENTER)

            # Press Enter to send (text already in box for direct URL method)
            msg_box.send_keys(Keys.ENTER)
            time.sleep(3)
            logger.info("Selenium: message sent successfully.")

        finally:
            driver.quit()

    def _wait_for_login(self, driver, wait) -> None:
        """Wait until WhatsApp Web is fully loaded and logged in."""
        from selenium.webdriver.common.by import By  # noqa: PLC0415
        from selenium.webdriver.support import expected_conditions as EC  # noqa: PLC0415

        logged_in_selectors = [
            '//div[@contenteditable="true"][@data-tab="3"]',
            '//div[@aria-label="Search input textbox"]',
            '//div[@aria-label="Zoeken in of nieuwe chat starten"]',
            '//div[contains(@aria-label,"Search")][@contenteditable="true"]',
            '//div[contains(@aria-label,"Zoek")][@contenteditable="true"]',
            # For direct URL: message box appears without needing search
            '//div[@contenteditable="true"][@data-tab="10"]',
            '//div[@aria-label="Type a message"][@contenteditable="true"]',
            '//div[@aria-label="Typ een bericht"][@contenteditable="true"]',
        ]
        logger.info(
            "Selenium: waiting up to %ds for WhatsApp Web login…",
            self._qr_timeout,
        )
        self._find_any(driver, wait, By.XPATH, logged_in_selectors)

    @staticmethod
    def _find_any(driver, wait, by, selectors: list[str]):
        """Return the first element matched by any selector in the list."""
        from selenium.webdriver.support import expected_conditions as EC  # noqa: PLC0415
        from selenium.common.exceptions import TimeoutException  # noqa: PLC0415

        for selector in selectors:
            try:
                return wait.until(
                    EC.presence_of_element_located((by, selector))
                )
            except TimeoutException:
                continue
        raise TimeoutException(
            f"None of the selectors matched: {selectors}"
        )


# ---------------------------------------------------------------------------
# Backend 3: WhatsApp Cloud API (Meta)
# ---------------------------------------------------------------------------


class WhatsAppCloudAPISender(WhatsAppSender):
    """
    Send via the official WhatsApp Business Cloud API.

    Required environment variables
    --------------------------------
    ``WHATSAPP_API_TOKEN``   Permanent system user token from Meta.
    ``WHATSAPP_PHONE_ID``    Phone-number ID from the Meta developer console.
    ``WHATSAPP_GROUP_ID``    Recipient phone number (``+31612345678``) or
                             a group chat ID if using the partner API.

    Note
    ----
    The Cloud API does not natively support group messages; use a
    broadcast list or a third-party WhatsApp BSP for group support.
    """

    _API_URL = "https://graph.facebook.com/v19.0/{phone_id}/messages"

    def __init__(self) -> None:
        self._token = os.getenv("WHATSAPP_API_TOKEN", "")
        self._phone_id = os.getenv("WHATSAPP_PHONE_ID", "")
        if not self._token or not self._phone_id:
            raise EnvironmentError(
                "WHATSAPP_API_TOKEN and WHATSAPP_PHONE_ID must be set for "
                "the Cloud API backend."
            )

    def send(self, recipient: str, message: str) -> None:
        import requests  # noqa: PLC0415

        url = self._API_URL.format(phone_id=self._phone_id)
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "to": recipient.lstrip("+"),
            "type": "text",
            "text": {"preview_url": False, "body": message},
        }

        logger.info("Cloud API: sending to %s.", recipient)
        response = requests.post(url, json=payload, headers=headers, timeout=30)
        try:
            response.raise_for_status()
        except requests.exceptions.HTTPError as exc:
            raise RuntimeError(
                f"WhatsApp Cloud API error {response.status_code}: "
                f"{response.text}"
            ) from exc

        logger.info("Cloud API: message sent successfully.")


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def create_sender() -> WhatsAppSender:
    """
    Instantiate the correct backend based on ``WHATSAPP_BACKEND`` env var.

    Values
    ------
    ``pywhatkit``  (default) | ``selenium`` | ``cloud_api``
    """
    backend = os.getenv("WHATSAPP_BACKEND", "pywhatkit").lower()
    logger.debug("Creating WhatsApp sender backend: %s", backend)

    if backend == "pywhatkit":
        return PyWhatKitSender()
    if backend == "selenium":
        headless = os.getenv("SELENIUM_HEADLESS", "true").lower() != "false"
        return SeleniumSender(headless=headless)
    if backend == "cloud_api":
        return WhatsAppCloudAPISender()

    raise ValueError(
        f"Unknown WHATSAPP_BACKEND '{backend}'. "
        "Choose from: pywhatkit, selenium, cloud_api"
    )
