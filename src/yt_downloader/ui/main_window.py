import logging
import os
import shutil

from PyQt5.QtCore import QDir, QModelIndex, QThread, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QButtonGroup,
    QFileSystemModel,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from yt_downloader.core.downloader import DownloadWorker
from yt_downloader.core.lookup import ReleaseLookupWorker
from yt_downloader.core.metadata import write_metadata, write_release_metadata
from yt_downloader.core.musicbrainz import (
    browser_search_url,
    parse_release_reference,
)
from yt_downloader.utils.filename import to_snake

logger = logging.getLogger("save")


class DownloaderApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Media Downloader")
        self.setGeometry(200, 200, 500, 700)
        self.temp_filepath = None
        self.selected_save_dir = None
        self.file_extension = None
        self.download_completed = False
        self.active_release_link = None
        self.lookup_thread = None
        self.lookup_worker = None
        self.init_ui()

    def init_ui(self):
        download_group = QGroupBox("Step 1: Download")
        download_layout = QVBoxLayout()

        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText(
            "Paste URL here (YouTube, Twitter, Instagram, TikTok, etc.)..."
        )
        download_layout.addWidget(QLabel("Enter URL:"))
        download_layout.addWidget(self.url_input)

        format_layout = QHBoxLayout()
        format_layout.addWidget(QLabel("Download as:"))
        self.audio_radio = QRadioButton("Audio Only")
        self.video_radio = QRadioButton("Video")
        self.video_radio.setChecked(True)

        self.format_button_group = QButtonGroup()
        self.format_button_group.addButton(self.audio_radio)
        self.format_button_group.addButton(self.video_radio)

        format_layout.addWidget(self.audio_radio)
        format_layout.addWidget(self.video_radio)
        download_layout.addLayout(format_layout)

        self.download_button = QPushButton("Download")
        download_layout.addWidget(self.download_button)
        download_group.setLayout(download_layout)

        self.metadata_group = QGroupBox("Step 2: Metadata")
        metadata_layout = QVBoxLayout()

        self.metadata_content = QWidget()
        fields_layout = QVBoxLayout(self.metadata_content)
        fields_layout.setContentsMargins(0, 0, 0, 0)
        fields_layout.addWidget(QLabel("Song name:"))
        self.title_input = QLineEdit()
        fields_layout.addWidget(self.title_input)
        fields_layout.addWidget(QLabel("Artist:"))
        self.artist_input = QLineEdit()
        fields_layout.addWidget(self.artist_input)
        fields_layout.addWidget(QLabel("MusicBrainz (Optional):"))
        self.musicbrainz_input = QLineEdit()
        self.musicbrainz_input.setPlaceholderText(
            "https://musicbrainz.org/release/..."
        )
        fields_layout.addWidget(self.musicbrainz_input)

        lookup_layout = QHBoxLayout()
        self.browser_lookup_button = QPushButton("Lookup in Browser")
        self.accept_button = QPushButton("Accept")
        self.accept_button.setEnabled(False)
        lookup_layout.addWidget(self.browser_lookup_button)
        lookup_layout.addWidget(self.accept_button)
        lookup_layout.addStretch()
        fields_layout.addLayout(lookup_layout)

        metadata_layout.addWidget(self.metadata_content)
        self.metadata_group.setLayout(metadata_layout)
        self.metadata_group.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Maximum
        )

        self.save_group = QGroupBox("Step 3: Saving")
        save_layout = QVBoxLayout()

        self.fs_model = QFileSystemModel()
        self.fs_model.setRootPath(QDir.homePath())
        self.fs_model.setFilter(QDir.NoDotAndDotDot | QDir.AllDirs)
        self.dir_tree = QTreeView()
        self.dir_tree.setModel(self.fs_model)
        self.dir_tree.setRootIndex(self.fs_model.index(QDir.homePath()))
        self.dir_tree.hideColumn(1)
        self.dir_tree.hideColumn(2)
        self.dir_tree.hideColumn(3)

        create_folder_layout = QHBoxLayout()
        self.create_folder_button = QPushButton("Create Folder")
        create_folder_layout.addWidget(self.create_folder_button)
        create_folder_layout.addStretch()

        filename_layout = QHBoxLayout()
        self.filename_input = QLineEdit()
        self.save_button = QPushButton("Save")
        filename_layout.addWidget(QLabel("File name:"))
        filename_layout.addWidget(self.filename_input)
        filename_layout.addWidget(self.save_button)
        save_layout.addWidget(self.dir_tree)
        save_layout.addLayout(create_folder_layout)
        save_layout.addLayout(filename_layout)
        self.save_group.setLayout(save_layout)

        main_layout = QVBoxLayout()
        main_layout.addWidget(download_group)
        main_layout.addWidget(self.metadata_group)
        main_layout.addWidget(self.save_group, 1)
        self.status_label = QLabel("Status: Ready")
        main_layout.addWidget(self.status_label)
        self.setLayout(main_layout)

        self.metadata_group.setEnabled(False)
        self.save_group.setEnabled(False)

        self.download_button.clicked.connect(self.start_download)
        self.dir_tree.clicked.connect(self.on_folder_selected)
        self.save_button.clicked.connect(self.save_file)
        self.create_folder_button.clicked.connect(self.create_folder)
        self.browser_lookup_button.clicked.connect(self.open_browser_lookup)
        self.accept_button.clicked.connect(self.accept_musicbrainz)
        self.musicbrainz_input.textChanged.connect(self.update_accept_state)
        self.musicbrainz_input.returnPressed.connect(self.accept_musicbrainz)
        self.title_input.textChanged.connect(self.update_suggested_filename)
        self.audio_radio.toggled.connect(self.update_audio_fields_visibility)
        self.video_radio.toggled.connect(self.update_audio_fields_visibility)
        self.update_audio_fields_visibility()

    def update_audio_fields_visibility(self):
        visible = self.audio_radio.isChecked() and self.download_completed
        self.metadata_content.setVisible(visible)

    def current_query(self):
        return (self.title_input.text().strip(), self.artist_input.text().strip())

    def update_accept_state(self):
        try:
            parse_release_reference(self.musicbrainz_input.text())
        except ValueError:
            valid = False
        else:
            valid = True
        self.accept_button.setEnabled(valid and self.lookup_thread is None)

    def open_browser_lookup(self):
        title, artist = self.current_query()
        if not title and not artist:
            self.status_label.setText("Status: Enter a song name or artist first.")
            return
        QDesktopServices.openUrl(QUrl(browser_search_url(title, artist)))
        self.status_label.setText(
            "Status: Open a release from the matching recording, "
            "then paste its link."
        )

    def accept_musicbrainz(self):
        if self.lookup_thread is not None:
            return

        try:
            mbid = parse_release_reference(self.musicbrainz_input.text())
        except ValueError as error:
            self.status_label.setText(f"Status: {error}")
            self.update_accept_state()
            return

        song_title = self.title_input.text().strip()
        if not song_title:
            self.status_label.setText(
                "Status: Enter a song name to match the track in that release."
            )
            return

        self.active_release_link = mbid
        self.accept_button.setEnabled(False)
        self.browser_lookup_button.setEnabled(False)
        self.status_label.setText("Status: Fetching release from MusicBrainz...")
        self.start_lookup_worker(ReleaseLookupWorker(mbid, song_title))

    def start_lookup_worker(self, worker):
        self.lookup_thread = QThread()
        self.lookup_worker = worker
        self.lookup_worker.moveToThread(self.lookup_thread)
        self.lookup_thread.started.connect(self.lookup_worker.run)
        self.lookup_worker.finished.connect(self.on_release_fetched)
        self.lookup_worker.error.connect(self.on_release_error)
        self.lookup_worker.finished.connect(self.lookup_thread.quit)
        self.lookup_worker.finished.connect(self.lookup_worker.deleteLater)
        self.lookup_worker.error.connect(self.lookup_thread.quit)
        self.lookup_worker.error.connect(self.lookup_worker.deleteLater)
        self.lookup_thread.finished.connect(self.on_lookup_thread_finished)
        self.lookup_thread.finished.connect(self.lookup_thread.deleteLater)
        self.lookup_thread.start()

    def on_release_fetched(self, result):
        if (
            self.active_release_link is None
            or not self.download_completed
            or not self.temp_filepath
        ):
            return

        tags = result.get("tags") or {}
        cover = result.get("cover")
        try:
            write_release_metadata(self.temp_filepath, tags, cover)
        except Exception as error:
            logger.error("Could not write tags: %s", error)
            self.active_release_link = None
            self.status_label.setText(f"Status: Could not write tags: {error}")
            return

        logger.info(
            "Wrote MusicBrainz tags to %s",
            os.path.basename(self.temp_filepath),
        )
        if tags.get("title"):
            self.title_input.setText(tags["title"])
        if tags.get("artist"):
            self.artist_input.setText(tags["artist"])
        self.active_release_link = None
        if cover:
            self.status_label.setText(
                "Status: Tags and cover applied. Save to finish."
            )
        else:
            self.status_label.setText(
                "Status: Tags applied, but cover art was not available. Save to finish."
            )

    def on_release_error(self, error_message):
        if self.active_release_link is None or not self.download_completed:
            return
        self.active_release_link = None
        self.status_label.setText(f"Status: {error_message}")

    def on_lookup_thread_finished(self):
        self.lookup_thread = None
        self.lookup_worker = None
        self.browser_lookup_button.setEnabled(True)
        self.update_accept_state()

    def start_download(self):
        video_url = self.url_input.text()
        if not video_url:
            return

        download_type = "audio" if self.audio_radio.isChecked() else "video"
        self.download_completed = False
        self.active_release_link = None
        self.update_audio_fields_visibility()
        self.download_button.setEnabled(False)
        self.metadata_group.setEnabled(False)
        self.save_group.setEnabled(False)

        self.thread = QThread()
        self.worker = DownloadWorker(video_url, download_type)
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.on_download_finished)
        self.worker.error.connect(self.on_download_error)
        self.worker.progress.connect(self.update_status)

        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.error.connect(self.thread.quit)
        self.worker.error.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

    def on_download_finished(self, temp_filepath, suggested_filename, title, artist):
        self.temp_filepath = temp_filepath
        self.download_completed = True
        self.file_extension = os.path.splitext(suggested_filename)[1]
        self.active_release_link = None
        self.title_input.setText(title)
        self.artist_input.setText(artist)
        self.musicbrainz_input.clear()
        self.update_accept_state()
        self.update_audio_fields_visibility()
        self.status_label.setText("Status: Download Complete! Edit details and save.")
        self.metadata_group.setEnabled(True)
        self.save_group.setEnabled(True)

    def on_download_error(self, error_message):
        QMessageBox.critical(self, "Download Error", error_message)
        self.download_button.setEnabled(True)

    def on_folder_selected(self, index):
        self.selected_save_dir = self.fs_model.filePath(index)

    def create_folder(self):
        if not self.selected_save_dir:
            QMessageBox.warning(self, "Warning", "Please select a folder first.")
            return

        folder_name, ok = QInputDialog.getText(
            self, "Create Folder", "Enter new folder name:"
        )
        if not ok or not folder_name:
            return

        new_folder_path = os.path.join(self.selected_save_dir, folder_name)
        try:
            os.makedirs(new_folder_path, exist_ok=True)
            self.fs_model.setRootPath(self.selected_save_dir)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create folder: {e}")

    def save_file(self):
        if not self.selected_save_dir or not self.temp_filepath:
            QMessageBox.warning(self, "Warning", "Please select a folder first.")
            return

        final_filename = self.filename_input.text()
        if not final_filename:
            QMessageBox.warning(self, "Warning", "Please enter a file name.")
            return

        destination_path = os.path.join(self.selected_save_dir, final_filename)

        if self.audio_radio.isChecked():
            title = self.title_input.text()
            artist = self.artist_input.text()
            try:
                write_metadata(self.temp_filepath, title, artist)
            except Exception as e:
                logger.warning("Could not write tags: %s", e)
                QMessageBox.warning(
                    self,
                    "Metadata Warning",
                    (
                        f"Could not write metadata to the file: {e}\n\n"
                        "The file will be saved without tags."
                    ),
                )

        if os.path.exists(destination_path):
            reply = QMessageBox.question(
                self,
                "Overwrite File",
                (
                    f'A file named "{final_filename}" already exists in this'
                    " folder.\n\n"
                    "Do you want to overwrite it?"
                ),
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        logger.info("Saving to %s", destination_path)
        try:
            shutil.move(self.temp_filepath, destination_path)
            logger.info("Saved %s", destination_path)
            QMessageBox.information(
                self, "Success", f"Media saved to:\n{destination_path}"
            )
        except Exception as e:
            logger.error("Could not save %s: %s", destination_path, e)
            QMessageBox.critical(self, "Error", f"Could not move file: {e}")
            return

        self.reset_ui()

    def update_suggested_filename(self):
        if not self.download_completed or not self.file_extension:
            return
        title = self.title_input.text()
        if not title:
            self.filename_input.setText("")
            return
        self.filename_input.setText(to_snake(title) + self.file_extension)

    def reset_ui(self):
        self.url_input.clear()
        self.download_button.setEnabled(True)
        self.metadata_group.setEnabled(False)
        self.save_group.setEnabled(False)
        self.title_input.clear()
        self.artist_input.clear()
        self.musicbrainz_input.clear()
        self.active_release_link = None
        self.update_accept_state()
        self.filename_input.clear()
        self.dir_tree.clearSelection()
        self.dir_tree.setCurrentIndex(QModelIndex())
        self.dir_tree.collapseAll()
        self.dir_tree.setRootIndex(self.fs_model.index(QDir.homePath()))
        self.dir_tree.scrollToTop()
        self.file_extension = None
        self.download_completed = False
        self.update_audio_fields_visibility()
        self.status_label.setText("Status: Ready")
        self.temp_filepath = None
        self.selected_save_dir = None

    def update_status(self, message):
        self.status_label.setText(f"Status: {message}")
