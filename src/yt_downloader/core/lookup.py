from PyQt5.QtCore import QObject, pyqtSignal

from yt_downloader.core.musicbrainz import fetch_release


class ReleaseLookupWorker(QObject):
    finished = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, reference, song_title):
        super().__init__()
        self.reference = reference
        self.song_title = song_title

    def run(self):
        try:
            result = fetch_release(self.reference, self.song_title)
            self.finished.emit(result)
        except Exception as error:
            self.error.emit(str(error))
