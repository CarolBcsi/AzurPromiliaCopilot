"""Read-only browser smoke test against an already running APC dashboard."""

import argparse
import json
import os
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    options = webdriver.ChromeOptions()
    for switch in ("--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"):
        options.add_argument(switch)
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    with webdriver.Chrome(service=Service(os.environ.get("CHROMEDRIVER", "/app/chromedriver")),
                          options=options) as driver:
        wait = WebDriverWait(driver, 30)
        driver.get(args.url)
        wait.until(lambda _: driver.find_element(By.ID, "serial").text == "127.0.0.1:15562")
        for label, width, height in (("desktop", 1440, 1000), ("mobile", 390, 844)):
            driver.set_window_size(width, height)
            for page in ("overview", "actions", "settings", "records"):
                driver.find_element(By.CSS_SELECTOR, f'.app-nav a[href="#{page}"]').click()
                wait.until(lambda _, page=page: driver.find_element(By.ID, page).is_displayed())
                if page == "settings":
                    wait.until(lambda _: len(driver.find_elements(By.CSS_SELECTOR, "#config-fields input")) > 2)
                layout = driver.execute_script("""
                    return {overflow:document.documentElement.scrollWidth-innerWidth,
                        controls:[...document.querySelectorAll('button,input,select')]
                          .filter(el=>el.getBoundingClientRect().width>0).length,
                        title:document.title};
                """)
                assert layout["overflow"] <= 1, (label, page, layout)
                assert layout["controls"] > 0, (label, page, layout)
                screenshot = args.output / f"{label}-{page}.png"
                assert driver.save_screenshot(str(screenshot)), ("screenshot_write_failed", str(screenshot))
                assert screenshot.is_file() and screenshot.stat().st_size > 0
                print(label, page, json.dumps(layout))
        severe = [row for row in driver.get_log("browser") if row["level"] == "SEVERE"]
        assert not severe, severe


if __name__ == "__main__":
    main()
