"""Render the desktop first-run page with a mocked, nonprivileged IPC contract."""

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
    parser.add_argument("page")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    options = webdriver.ChromeOptions()
    for switch in ("--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--no-proxy-server"):
        options.add_argument(switch)
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    with webdriver.Chrome(service=Service(os.environ.get("CHROMEDRIVER", "/app/chromedriver")),
                          options=options) as driver:
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": """
            window.apcSetup = {
              read: async () => ({version:'0.2.0-beta.1',localAvailable:true,busy:false}),
              submit: async value => { window.submitted=value; return {ok:true}; },
              onProgress: callback => { window.reportProgress=callback; }
            };
        """})
        wait = WebDriverWait(driver, 10)
        for label, width, height in (("desktop", 580, 650), ("compact", 390, 650)):
            driver.set_window_size(width, height)
            driver.get(args.page)
            wait.until(lambda _: driver.find_element(By.ID, "version").text == "v0.2.0-beta.1")
            assert driver.find_element(By.ID, "local-fields").is_displayed()
            for mode in ("local", "remote"):
                driver.find_element(By.ID, mode+"-mode").click()
                assert driver.execute_script("return document.documentElement.scrollWidth <= innerWidth")
                assert driver.save_screenshot(str(args.output / f"{label}-{mode}.png"))
            driver.find_element(By.ID, "start").click()
            wait.until(lambda _: driver.find_element(By.ID, "progress").is_displayed())
            assert driver.execute_script("return window.submitted.mode") == "remote"
            driver.execute_script("window.reportProgress({phase:'installing',message:'正在安装运行环境'});")
            assert driver.find_element(By.ID, "message").text == "正在安装运行环境"
            assert driver.save_screenshot(str(args.output / f"{label}-progress.png"))
            print(json.dumps({"viewport": label, "local": True, "remote": True, "submit": True}))
        severe = [row for row in driver.get_log("browser") if row["level"] == "SEVERE"]
        assert not severe, severe


if __name__ == "__main__":
    main()
