import 'dart:io';
import 'dart:typed_data';

typedef SavedResume = ({Uint8List bytes, String filename});

/// The saved resume while one Copilot screen is open. Downloaded once, kept in
/// memory, and written to the app's private cache only when a site opens its
/// own file chooser. [dispose] deletes that copy.
class CopilotResumeFile {
  CopilotResumeFile(this._download, {Directory? cache})
    : _cache = cache ?? Directory.systemTemp;

  final Future<SavedResume> Function() _download;
  final Directory _cache;
  Future<SavedResume>? _pending;
  Directory? _dir;
  bool _disposed = false;

  static const _prefix = 'nextrole_resume_';

  /// A failed download is not remembered, so the next tap tries again.
  Future<SavedResume> load() => _pending ??= _fetch();

  Future<SavedResume> _fetch() async {
    try {
      return await _download();
    } catch (_) {
      _pending = null;
      rethrow;
    }
  }

  /// A `file:` address the web view can read. The site reads the file when the
  /// form is sent, so the copy has to stay until the screen closes.
  Future<String> tempUri() async {
    final resume = await load();
    if (_disposed) throw StateError('The page was closed');
    final dir = _dir ??= _cache.createTempSync(_prefix);
    final file = File('${dir.path}${Platform.pathSeparator}${resume.filename}');
    if (!file.existsSync() || file.lengthSync() != resume.bytes.length) {
      file.writeAsBytesSync(resume.bytes, flush: true);
    }
    return Uri.file(file.path).toString();
  }

  void dispose() {
    _disposed = true;
    _pending = null;
    final dir = _dir;
    _dir = null;
    if (dir != null) _delete(dir);
  }

  /// Removes copies left behind when Android ended the app mid-form.
  static void sweep([Directory? cache]) {
    try {
      for (final entry in (cache ?? Directory.systemTemp).listSync()) {
        if (entry is Directory &&
            entry.uri.pathSegments
                .lastWhere((s) => s.isNotEmpty, orElse: () => '')
                .startsWith(_prefix)) {
          _delete(entry);
        }
      }
    } on FileSystemException {
      // The cache folder is not readable; there is nothing to clean.
    }
  }

  static void _delete(Directory dir) {
    try {
      dir.deleteSync(recursive: true);
    } on FileSystemException {
      // Still open somewhere. The next sweep removes it.
    }
  }
}
