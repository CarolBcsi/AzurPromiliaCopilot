from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer, getnow
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CANCEL, POPUP_CONFIRM
from assets.redeem.asset import (
    REDEEM_CHECK, REDEEM_ENTER, REDEEM_INPUT, REDEEM_INPUT_EMPTY, SETTINGS_ACCOUNT_ON, SETTINGS_GOTO_ACCOUNT)
from module.base.lang import game_lang
from module.ocr.ocr import Ocr
from tasks.base.page import page_settings
from tasks.base.ui import UI
from tasks.redeem.codes import (
    CODE_FORMAT, drop_mistyped, parse_codes, parse_record, record_line, result_match, same_code, unknown_result)
from tasks.redeem.public import public_codes

# The field of the dialog, and the message of the result dialog in one line at the same place
OCR_REDEEM_FIELD = Ocr((420, 330, 830, 358), name='OCR_REDEEM_FIELD')
OCR_REDEEM_RESULT = Ocr((250, 335, 1030, 380), name='OCR_REDEEM_RESULT')


class Redeem(UI):
    def redeem_pending(self):
        """
        Returns:
            list[str]: Codes never tried: the player's own, then the public ones that still work
        """
        codes = parse_codes(self.config.Redeem.Codes)
        if self.config.Redeem.PublicCodes:
            codes += [code for code in public_codes(game_lang(), getnow()) if code not in codes]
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

    def redeem_record_check(self):
        """
        Take the codes the cloud client typed wrong out of the record, once
        """
        if self.config.Redeem.RecordChecked or not getattr(self.device, 'is_cloud_web', False):
            return
        record, dropped = drop_mistyped(self.config.Redeem.Record)
        if dropped:
            logger.info(f'Typed wrong by an older version, try again: {dropped}')
            self.config.Redeem.Record = record
        self.config.Redeem.RecordChecked = True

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
            bool: If the input box / virtual IME is open over the game (Android IME or CloudWeb IME)
        """
        return self.device.is_ime_shown()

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
        Type into the game's focused input box, clearing any previous value first, then commit with ENTER.
        """
        logger.info(f'Type code: {code}')
        self.device.input_text(code, name='REDEEM_TYPE', clear=True)

    def redeem_input(self, code):
        """
        Returns:
            bool: If the field holds the code, read back. A wrong text would be refused as a code that does not exist

        Pages:
            in: the dialog 兑换码
            out: the dialog 兑换码, the code in the field
        """
        logger.hr('Redeem input', level=3)
        typed = False
        tries = 0
        for _ in self.loop(timeout=60):
            if self.is_ime_shown():
                if not typed:
                    self.redeem_type(code)
                    typed = True
                    tries += 1
                continue
            if self.is_redeem_input():
                if typed and not self.appear(REDEEM_INPUT_EMPTY):
                    text = OCR_REDEEM_FIELD.ocr_single_line(self.device.image)
                    if same_code(text, code):
                        return True
                    logger.warning(f'The field reads {text!r}, not {code}')
                    if tries >= 3:
                        break
                # Empty, or what a previous run left in it
                if self.appear_then_click(REDEEM_INPUT, interval=3):
                    typed = False
                    continue
        return False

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
            RedeemResult | None: None if the game answered nothing or the code could not be typed

        Pages:
            in: the dialog 兑换码
            out: the dialog 兑换码, field empty
        """
        logger.hr(f'Redeem {code}', level=2)
        result = None
        for _ in range(3):
            if not self.redeem_input(code):
                logger.warning(f'{code} could not be typed, it is not submitted')
                break
            message = self.redeem_submit()
            if not message:
                logger.warning('Code lost before it was confirmed, type it again')
                continue
            # An answer not known is recorded as it reads, a code is never sent again on a guess
            result = result_match(message) or unknown_result(message)
            logger.attr('RedeemResult', f'{result} ({message})')
            if result.final:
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
        self.redeem_record_check()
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
