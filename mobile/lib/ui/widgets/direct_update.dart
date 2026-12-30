import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../theme.dart';
import 'nextrole.dart';

enum _Stage {
  idle,
  checking,
  current,
  offered,
  downloading,
  ready,
  opening,
  permission,
  opened,
  failed,
}

typedef _Release = ({int code, String name, String notes, int bytes});

class _Status {
  const _Status(this.stage, {this.release, this.message});
  final _Stage stage;
  final _Release? release;
  final String? message;
  bool get busy => const {
    _Stage.checking,
    _Stage.downloading,
    _Stage.opening,
  }.contains(stage);
}

final _updates = NotifierProvider<_Updates, _Status>(_Updates.new);

class _Updates extends Notifier<_Status> {
  static const bridge = MethodChannel('nextrole/updates');
  bool _checked = false;
  int _generation = 0;

  @override
  _Status build() => const _Status(_Stage.idle);

  Future<void> check({bool silent = false}) async {
    if (state.busy || (silent && _checked)) return;
    _checked = true;
    // A slow background check must not leave the Settings action spinning.
    final generation = ++_generation;
    if (!silent) state = const _Status(_Stage.checking);
    try {
      final query = bridge.invokeMapMethod<String, Object?>('check');
      final data = await (silent
          ? query
          : query.timeout(const Duration(seconds: 45)));
      if (!ref.mounted || generation != _generation) return;
      if (data == null) throw const FormatException();
      final installed = data['installed']! as int;
      final code = data['code']! as int;
      if (code <= installed) {
        state = _Status(
          _Stage.current,
          message: 'Build $installed is up to date.',
        );
      } else {
        state = _Status(
          _Stage.offered,
          release: (
            code: code,
            name: data['name']! as String,
            bytes: data['bytes']! as int,
            notes: data['notes']! as String,
          ),
        );
      }
    } catch (error) {
      if (ref.mounted && generation == _generation) {
        state = silent ? const _Status(_Stage.idle) : _failure(error);
      }
    }
  }

  _Status _failure(Object error) => _Status(
    _Stage.failed,
    message: switch (error) {
      PlatformException(code: 'untrusted') => 'Update verification failed. Check for a new release before trying again.',
      PlatformException(code: 'installer') => 'Android could not open the installer. Check your installation permissions.',
      PlatformException(code: 'settings') => 'Open Android settings, find Install unknown apps, then select Job Seeker.',
      MissingPluginException() => 'Updates are available on Android only.',
      _ => 'Could not get the update. Check your connection and available storage.',
    },
  );

  Future<void> run(String action) async {
    final release = state.release;
    if (state.busy || release == null) return;
    final downloading = action == 'download';
    state = _Status(
      downloading ? _Stage.downloading : _Stage.opening,
      release: release,
    );
    try {
      final result = await bridge.invokeMethod<String>(action);
      if (!ref.mounted) return;
      final next = switch (action) {
        'download' => _Stage.ready,
        'permission' => _Stage.permission,
        _ => result == 'permission' ? _Stage.permission : _Stage.opened,
      };
      state = _Status(next, release: release);
    } catch (error) {
      if (!ref.mounted) return;
      final failure = _failure(error);
      if (error is PlatformException &&
          (error.code == 'settings' || error.code == 'installer')) {
        state = _Status(
          error.code == 'settings' ? _Stage.permission : _Stage.ready,
          release: release,
          message: failure.message,
        );
      } else {
        state = failure;
      }
    }
  }
}

/// Home checks once per session. Settings can refresh without a Job Hub connection.
class DirectUpdatePanel extends ConsumerStatefulWidget {
  const DirectUpdatePanel({
    super.key,
    this.settings = false,
    this.afterFirstFrame,
  });
  final bool settings;

  /// Completes when the silent check may start. Defaults to the first
  /// rasterized frame so the check never overlaps cold-start rendering.
  @visibleForTesting
  final Future<void> Function()? afterFirstFrame;
  @override
  ConsumerState<DirectUpdatePanel> createState() => _DirectUpdatePanelState();
}

class _DirectUpdatePanelState extends ConsumerState<DirectUpdatePanel> {
  @override
  void initState() {
    super.initState();
    if (!widget.settings) {
      final wait =
          widget.afterFirstFrame ??
          () => WidgetsBinding.instance.waitUntilFirstFrameRasterized;
      unawaited(
        Future<void>.sync(wait).then((_) {
          if (mounted) {
            unawaited(ref.read(_updates.notifier).check(silent: true));
          }
        }, onError: (Object _) {}),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final status = ref.watch(_updates);
    final controller = ref.read(_updates.notifier);
    final release = status.release;
    if (!widget.settings && release == null && status.stage != _Stage.failed) {
      return const SizedBox.shrink();
    }
    final stage = status.stage;
    final body = nrText(
      context,
      size: 14,
      color: AppTheme.textSecondaryOf(context),
    );
    final hint = switch (stage) {
      _Stage.checking => 'Checking for updates…',
      _Stage.downloading => 'Downloading and verifying the update…',
      _Stage.opening => 'Opening Android…',
      _Stage.permission =>
        'Select Job Seeker and turn on “Allow from this source”. Return here and tap Install update. You can turn the permission off again afterward.',
      _Stage.ready => 'Verified. Android will ask you to confirm installation.',
      _Stage.opened =>
        'If you closed the installer, tap Install update to try again.',
      _ => null,
    };
    // Nothing to install: one quiet row in Settings instead of a panel.
    if (widget.settings &&
        release == null &&
        (stage == _Stage.idle || stage == _Stage.current)) {
      return NrGroup(
        key: const ValueKey('direct-update'),
        children: [
          NrListRow(
            title: 'Check for updates',
            subtitle: status.message ?? 'See if a newer NextRole is ready.',
            icon: 'download',
            onTap: controller.check,
          ),
        ],
      );
    }
    return Container(
      key: const ValueKey('direct-update'),
      margin: const EdgeInsets.only(top: 16),
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: AppTheme.primarySoftOf(context),
        borderRadius: BorderRadius.circular(AppTheme.radiusField),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            release == null ? 'App updates' : 'A new version is ready',
            style: nrText(context, size: 18, weight: FontWeight.w700),
          ),
          if (release != null) ...[
            const SizedBox(height: 4),
            Text(release.notes, style: body),
            const SizedBox(height: 4),
            Text(
              'NextRole ${release.name}, Build ${release.code}, '
              '${(release.bytes / 1000000).toStringAsFixed(1)} MB, signed',
              style: body.copyWith(fontSize: 13),
            ),
          ],
          if (status.message != null) ...[
            const SizedBox(height: 6),
            Text(status.message!, style: body),
          ],
          if (hint != null) ...[
            const SizedBox(height: 6),
            Text(hint, style: body),
          ],
          if (status.busy) ...[
            const SizedBox(height: 12),
            const LinearProgressIndicator(),
          ] else ...[
            if (stage == _Stage.offered)
              _action('Download update', 'download', controller),
            if (stage == _Stage.permission)
              _action('Open Android settings', 'permission', controller),
            if (stage == _Stage.ready ||
                stage == _Stage.permission ||
                stage == _Stage.opened)
              _action('Install update', 'install', controller),
            if (widget.settings || stage == _Stage.failed)
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton(
                  onPressed: controller.check,
                  child: const Text('Check for updates'),
                ),
              ),
          ],
        ],
      ),
    );
  }

  Widget _action(String label, String action, _Updates controller) => Padding(
    padding: const EdgeInsets.only(top: 14),
    child: NrButton(label: label, onPressed: () => controller.run(action)),
  );
}
