import re

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from assets.redeem.asset import (
    REDEEM_CHECK, REDEEM_ENTER, REDEEM_INPUT, REDEEM_INPUT_EMPTY, SETTINGS_ACCOUNT_ON, SETTINGS_GOTO_ACCOUNT)
from module.ocr.ocr import Ocr
from tasks.base.page import page_settings
from tasks.base.ui import UI
from tasks.redeem.codes import CODE_FORMAT, parse_codes, parse_record, record_line, result_match

# The message of the result dialog, one line in the middle of the dialog
OCR_REDEEM_RESULT = Ocr((250, 335, 1030, 380), name='OCR_REDEEM_RESULT')
# Android key codes
KEYCODE_ENTER = 66
KEYCODE_DEL = 67
KEYCODE_MOVE_END = 123


class Redeem(UI):
    def redeem_pending(self):
        """
        Returns:
            list[str]: Codes of the config that were never tried
        """
        codes = parse_codes(self.config.Redeem.Codes)
        done = parse_record(self.config.Redeem.Record)
        pending = []
        for code in codes:
            if code in done:
                continue
            if not CODE_FORMAT.match(code):
                logger.warning(f'Not a gift code, skipped: {code!r}')
                continue
            pending.append(code)
        return pending

    def redeem_record(self, code, result):
        """
        Remember the result of a code, so it is never submitted again
        """
        line = record_line(code, result)
        logger.info(f'Redeem record: {line}')
        record = self.config.Redeem.Record.rstrip('\n')
        self.config.Redeem.Record = f'{record}\n{line}' if record else line

    def is_redeem_input(self):
        """
        Returns:
            bool: If on the dialog 兑换码 with its field. The result dialog has the same title but no field.
        """
        return self.appear(REDEEM_CHECK) and self.appear(REDEEM_INPUT)

    def is_ime_shown(self):
        """
        Returns:
            bool: If the keyboard of Android is up. The game types into an input box of Android over
                the game, whichever keyboard the device has
        """
        output = self.device.adb_shell(['dumpsys', 'input_method'])
        return bool(re.search(r'mInputShown=true', output))

    def redeem_enter(self):
        """
        Pages:
            in: Any
            out: the dialog 兑换码
        """
        logger.hr('Redeem enter', level=2)
        self.device.screenshot()
        # A rerun may find the dialog or a result still open
        if not self.appear(REDEEM_CHECK):
            self.ui_ensure(page_settings)
        for _ in self.loop():
            if self.is_redeem_input():
                break
            # A result left open
            if self.appear(REDEEM_CHECK) and self.appear_then_click(POPUP_CONFIRM, interval=2):
                continue
            if self.appear_then_click(REDEEM_ENTER, interval=3):
                continue
            if self.appear(SETTINGS_ACCOUNT_ON):
                continue
            if self.appear_then_click(SETTINGS_GOTO_ACCOUNT, interval=3):
                continue

    def redeem_type(self, code):
        """
        Type into the input box of Android, it holds what the field had: clear it first.
        ENTER commits the text to the game and closes the box.
        """
        logger.info(f'Type code: {code}')
        self.device.adb_shell(['input', 'keyevent', str(KEYCODE_MOVE_END)] + [str(KEYCODE_DEL)] * 40)
        self.device.adb_shell(['input', 'text', code])
        self.device.adb_shell(['input', 'keyevent', str(KEYCODE_ENTER)])

    def redeem_input(self, code):
        """
        Pages:
            in: the dialog 兑换码
            out: the dialog 兑换码, the code in the field
        """
        logger.hr('Redeem input', level=3)
        typed = False
        for _ in self.loop():
            if self.is_ime_shown():
                if not typed:
                    self.redeem_type(code)
                    typed = True
                continue
            if self.is_redeem_input():
                if typed and not self.appear(REDEEM_INPUT_EMPTY):
                    break
                # Empty, or what a previous run left in it
                if self.appear_then_click(REDEEM_INPUT, interval=3):
                    typed = False
                    continue

    def redeem_submit(self):
        """
        Confirm the code and read the result.

        Returns:
            str: Message of the result dialog, '' if the field was empty

        Pages:
            in: the dialog 兑换码, the code in the field
            out: the dialog 兑换码, field empty
        """
        logger.hr('Redeem submit', level=3)
        message = ''
        confirmed = False
        # The message fades in with its dialog, read it until it is a known one
        unknown = Timer(3, count=6)
        # The field may empty itself before the result shows
        waiting = Timer(3, count=6)
        for _ in self.loop():
            if self.is_redeem_input():
                if self.appear(REDEEM_INPUT_EMPTY):
                    # Back to an empty field after the result, or nothing was typed
                    if message or not confirmed:
                        break
                    if not waiting.started():
                        waiting.start()
                    if waiting.reached():
                        break
                    continue
                # The code in the field: confirm it, again if the tap got lost
                if self.appear_then_click(POPUP_CONFIRM, interval=5):
                    confirmed = True
                    continue
                continue
            # The result: title 兑换码, the message and a single 确认
            if self.appear(REDEEM_CHECK) and self.appear(POPUP_CONFIRM):
                confirmed = True
                if result_match(message) is None:
                    message = OCR_REDEEM_RESULT.ocr_single_line(self.device.image)
                    if result_match(message) is None:
                        if not unknown.started():
                            unknown.start()
                        if not unknown.reached():
                            continue
                        logger.warning(f'Unknown redeem result: {message}')
                if self.appear_then_click(POPUP_CONFIRM, interval=2):
                    continue
        return message

    def redeem_code(self, code):
        """
        Returns:
            RedeemResult | None: None if the game answered nothing known

        Pages:
            in: the dialog 兑换码
            out: the dialog 兑换码, field empty
        """
        logger.hr(f'Redeem {code}', level=2)
        result = None
        for _ in range(3):
            self.redeem_input(code)
            message = self.redeem_submit()
            if not message:
                logger.warning('Code lost before it was confirmed, type it again')
                continue
            result = result_match(message)
            logger.attr('RedeemResult', f'{result} ({message})')
            if result is None or result.final:
                break
            # 点击过快: the server takes one code at a time, wait and send it again
            Timer(5).start().wait()
        return result

    def redeem_exit(self):
        """
        Pages:
            in: the dialog 兑换码
            out: page_settings
        """
        for _ in self.loop():
            if self.appear(SETTINGS_ACCOUNT_ON):
                break
            if self.is_redeem_input() and self.appear_then_click(POPUP_CANCEL, interval=3):
                continue
            # A result left open
            if self.appear(REDEEM_CHECK) and self.appear_then_click(POPUP_CONFIRM, interval=2):
                continue

    @alasio_task('Redeem')
    def run(self):
        codes = self.redeem_pending()
        logger.attr('RedeemPending', codes)
        if codes:
            self.redeem_enter()
            redeemed = 0
            for code in codes:
                result = self.redeem_code(code)
                if result is not None and result.final:
                    self.redeem_record(code, result)
                    if result.name == 'redeemed':
                        redeemed += 1
            self.redeem_exit()
            logger.attr('Redeemed', redeemed)
            # The rewards are mailed
            if redeemed:
                self.config.task_call('Freebies', force_call=False)
        self.config.task_delay(server_update=True)
