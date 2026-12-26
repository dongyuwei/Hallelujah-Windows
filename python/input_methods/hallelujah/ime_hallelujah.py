import os
import string
import threading
from pathlib import Path

from loguru import logger

from keycodes import (
    VK_BACK,
    VK_CONTROL,
    VK_DOWN,
    VK_ESCAPE,
    VK_LEFT,
    VK_MENU,
    VK_NEXT,
    VK_OEM_3,
    VK_PRIOR,
    VK_RETURN,
    VK_RIGHT,
    VK_SHIFT,
    VK_SPACE,
    VK_UP,
)
from textService import COMMAND_LEFT_CLICK, TextService

try:
    from .engine import HallelujahEngine
except ImportError:
    from engine import HallelujahEngine

IPA_TOGGLE_BUTTON_ID = "hallelujah-ipa-toggle"
COMMAND_TOGGLE_IPA = 1001
IPA_TOGGLE_TOOLTIP = "Toggle IPA and translation (Ctrl+`)"
PAGE_SIZE = 9
CANDIDATE_POOL_LIMIT = 50

_default_engine = None
_default_engine_lock = threading.Lock()
_logging_configured = False


def configure_logging():
    global _logging_configured
    if _logging_configured:
        return
    local_appdata = (
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("userprofile")
        or os.environ.get("USERPROFILE")
        or str(Path.home())
    )
    log_dir = Path(local_appdata) / "PIME" / "Log"
    log_dir.mkdir(parents=True, exist_ok=True)
    logger.add(
        str(log_dir / "PIME-hallelujah.log"),
        rotation="10 MB",
        retention="7 days",
        encoding="utf-8",
    )
    _logging_configured = True


def get_default_engine() -> HallelujahEngine:
    global _default_engine
    if _default_engine is None:
        with _default_engine_lock:
            if _default_engine is None:
                configure_logging()
                _default_engine = HallelujahEngine()
    return _default_engine


class HallelujahTextService(TextService):
    def __init__(self, client, engine=None):
        TextService.__init__(self, client)
        self.engine = engine if engine is not None else get_default_engine()
        self.icon_dir = os.path.abspath(os.path.dirname(__file__))
        self._candidate_items = []
        self._all_candidate_items = []
        self._candidate_page = 0

    @property
    def showIPA(self):
        return self.engine.show_ipa

    @showIPA.setter
    def showIPA(self, value):
        self.engine.show_ipa = bool(value)

    def onActivate(self):
        TextService.onActivate(self)
        self.customizeUI(
            candFontSize=14,
            candPerRow=1,
            candUseCursor=True,
            candFontName="MingLiu",
        )
        self.setSelKeys("123456789")
        self.addButton(
            IPA_TOGGLE_BUTTON_ID,
            icon=os.path.join(self.icon_dir, "icon.ico"),
            text="IPA",
            tooltip=IPA_TOGGLE_TOOLTIP,
            type="toggle",
            toggled=self.showIPA,
            commandId=COMMAND_TOGGLE_IPA,
        )

    def onDeactivate(self):
        self.clear()
        self.removeButton(IPA_TOGGLE_BUTTON_ID)
        TextService.onDeactivate(self)

    def checkConfigChange(self):
        self.engine.reload_substitutions()

    def onCompositionTerminated(self, forced):
        TextService.onCompositionTerminated(self, forced)
        self.clear()

    def onCommand(self, commandId, commandType):
        if commandId == COMMAND_TOGGLE_IPA and commandType == COMMAND_LEFT_CLICK:
            self._toggle_ipa()

    def _toggle_ipa(self):
        logger.info("Toggle IPA/translation: {}", not self.showIPA)
        self.showIPA = not self.showIPA
        self.changeButton(
            IPA_TOGGLE_BUTTON_ID,
            toggled=self.showIPA,
            tooltip=IPA_TOGGLE_TOOLTIP,
        )
        if self.compositionString:
            self.inputWithCandidates(self.compositionString)

    def filterKeyDown(self, keyEvent):
        if keyEvent.isKeyDown(VK_MENU):
            return False

        if keyEvent.isKeyDown(VK_CONTROL):
            return keyEvent.keyCode == VK_OEM_3

        if self.isComposing():
            return keyEvent.keyCode not in (VK_SHIFT, VK_CONTROL)

        if not keyEvent.isPrintableChar() or keyEvent.keyCode == VK_SPACE:
            return False

        char_str = chr(keyEvent.charCode)
        return char_str.isalpha() or char_str in string.punctuation

    def getCandidates(self, prefix):
        return [
            candidate.display_text
            for candidate in self.engine.candidates(
                prefix, show_ipa=self.showIPA, limit=PAGE_SIZE
            )
        ]

    def inputWithCandidates(self, input):
        self._all_candidate_items = self.engine.candidates(
            input, show_ipa=self.showIPA, limit=CANDIDATE_POOL_LIMIT
        )
        self._candidate_page = 0
        self._sync_candidate_page(0)

        self.setCompositionString(input)
        self.setCompositionCursor(len(input))
        self.setCandidateCursor(0)
        self.setShowCandidates(bool(self._all_candidate_items))

    def _sync_candidate_page(self, cursor_in_page):
        page_count = max(
            1,
            (len(self._all_candidate_items) + PAGE_SIZE - 1) // PAGE_SIZE,
        )
        self._candidate_page = max(0, min(self._candidate_page, page_count - 1))
        start = self._candidate_page * PAGE_SIZE
        self._candidate_items = self._all_candidate_items[
            start : start + PAGE_SIZE
        ]
        max_cursor = max(0, len(self._candidate_items) - 1)
        self.setCandidateCursor(max(0, min(cursor_in_page, max_cursor)))
        self.setCandidateList(
            [candidate.display_text for candidate in self._candidate_items]
        )

    def _goto_page(self, page, cursor_in_page=0):
        max_page = max(0, (len(self._all_candidate_items) - 1) // PAGE_SIZE)
        target_page = max(0, min(page, max_page))
        if target_page == self._candidate_page and self._candidate_items:
            return
        self._candidate_page = target_page
        self._sync_candidate_page(cursor_in_page)

    def _move_candidate_cursor(self, delta):
        if not self._all_candidate_items:
            return
        total = len(self._all_candidate_items)
        current = self._candidate_page * PAGE_SIZE + self.candidateCursor
        new_index = max(0, min(total - 1, current + delta))
        self._candidate_page, cursor_in_page = divmod(new_index, PAGE_SIZE)
        self._sync_candidate_page(cursor_in_page)

    def clear(self):
        self._candidate_items = []
        self._all_candidate_items = []
        self._candidate_page = 0
        self.setCandidateList([])
        self.setCandidateCursor(0)
        self.setShowCandidates(False)
        self.setCompositionString("")
        self.setCompositionCursor(0)

    def getOutput(self, chrStr):
        if self._candidate_items and 0 <= self.candidateCursor < len(
            self._candidate_items
        ):
            output = self._candidate_items[self.candidateCursor].commit_text
        else:
            output = self.compositionString
        return output + chrStr

    def onKeyDown(self, keyEvent):
        if keyEvent.isKeyDown(VK_CONTROL):
            if keyEvent.keyCode == VK_OEM_3:
                self._toggle_ipa()
                return True
            return False

        if keyEvent.isKeyDown(VK_MENU):
            return False

        key_code = keyEvent.keyCode
        if not self.isComposing() and key_code in (
            VK_RETURN,
            VK_BACK,
            VK_ESCAPE,
            VK_PRIOR,
            VK_NEXT,
            VK_UP,
            VK_DOWN,
            VK_LEFT,
            VK_RIGHT,
            VK_SPACE,
        ):
            return False

        if key_code == VK_ESCAPE:
            self.clear()
            return True

        if self.showCandidates and self._all_candidate_items:
            if key_code == VK_NEXT:
                self._goto_page(self._candidate_page + 1, 0)
                return True
            if key_code == VK_PRIOR:
                self._goto_page(self._candidate_page - 1, 0)
                return True
            if key_code in (VK_UP, VK_LEFT):
                self._move_candidate_cursor(-1)
                return True
            if key_code in (VK_DOWN, VK_RIGHT):
                self._move_candidate_cursor(1)
                return True

        if (
            self.showCandidates
            and not keyEvent.isKeyDown(VK_SHIFT)
            and ord("1") <= key_code <= ord("9")
        ):
            index = key_code - ord("1")
            if index < len(self._candidate_items):
                candidate = self._candidate_items[index]
                self.setCommitString(candidate.commit_text + " ")
                self.clear()
                return True

        if key_code == VK_RETURN:
            self.setCommitString(self.getOutput(""))
            self.clear()
            return True

        if key_code == VK_BACK:
            if len(self.compositionString) > 1:
                self.inputWithCandidates(self.compositionString[:-1])
            else:
                self.clear()
            return True

        char_str = chr(keyEvent.charCode)
        if key_code == VK_SPACE:
            self.setCommitString(self.getOutput(" "))
            self.clear()
            return True

        if char_str in string.punctuation:
            self.setCommitString(self.getOutput(char_str))
            self.clear()
            return True

        if char_str.isalpha():
            self.inputWithCandidates(self.compositionString + char_str)
            return True

        if keyEvent.isPrintableChar():
            self.setCommitString(self.getOutput(char_str))
            self.clear()
            return True

        return False
