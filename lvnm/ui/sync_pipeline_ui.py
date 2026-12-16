from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QMessageBox, QProgressDialog


def bind_sync_pipeline_ui(parent, pipeline, allow_proceed_on_error: bool = True) -> QProgressDialog:
    """为同步管线绑定进度条与错误提示弹窗，返回创建的进度对话框。"""
    progress = QProgressDialog("", None, 0, 0, parent)
    progress.setWindowModality(Qt.WindowModal)
    progress.setWindowTitle(QCoreApplication.translate("SyncPipelineUI", "Cloud Sync"))
    progress.setWindowFlags(progress.windowFlags() & ~Qt.WindowCloseButtonHint)

    pipeline.started.connect(progress.show)
    pipeline.step_changed.connect(progress.setLabelText)
    pipeline.progress_closed.connect(progress.close)

    def handle_failure(error_message: str, respond) -> None:
        if allow_proceed_on_error:
            reply = QMessageBox.question(
                parent,
                QCoreApplication.translate("SyncPipelineUI", "Sync Failed"),
                QCoreApplication.translate(
                    "SyncPipelineUI",
                    "Cloud sync failed:\n\n{}\n\n"
                    "Do you want to launch the game anyway using local data?",
                ).format(error_message),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            respond(reply == QMessageBox.Yes)
            return

        QMessageBox.critical(
            parent,
            QCoreApplication.translate("SyncPipelineUI", "Sync Failed"),
            QCoreApplication.translate("SyncPipelineUI", "Cloud sync failed:\n\n{}").format(error_message),
        )
        respond(False)

    pipeline.set_failure_handler(handle_failure)
    return progress
