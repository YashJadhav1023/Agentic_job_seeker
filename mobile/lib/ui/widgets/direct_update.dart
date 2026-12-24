import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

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
    final theme = Theme.of(context);
    final stage = status.stage;
    return Card(
      margin: const EdgeInsets.only(top: 12),
      color: theme.colorScheme.primaryContainer,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: DefaultTextStyle(
          style: theme.textTheme.bodyMedium!.copyWith(
            color: theme.colorScheme.onPrimaryContainer,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                release == null
                    ? 'App updates'
                    : 'NextRole ${release.name} · Build ${release.code}',
                style: const TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 16,
                ),
              ),
              const SizedBox(height: 6),
              if (release != null) ...[
                Text(release.notes),
                const SizedBox(height: 6),
                Text(
                  'Signed APK · ${(release.bytes / 1000000).toStringAsFixed(1)} MB',
                ),
              ],
              if (status.message != null) Text(status.message!),
              if (status.busy) ...[
                Text(switch (stage) {
                  _Stage.checking => 'Checking for updates…',
                  _Stage.downloading => 'Downloading and verifying the update…',
                  _ => 'Opening Android…',
                }),
                const SizedBox(height: 8),
                const LinearProgressIndicator(),
              ] else ...[
                if (stage == _Stage.permission)
                  const Text(
                    'Select Job Seeker and turn on “Allow from this source”. Return here and tap Install update. You can turn the permission off again afterward.',
                  ),
                if (stage == _Stage.ready)
                  const Text(
                    'Verified. Android will ask you to confirm installation.',
                  ),
                if (stage == _Stage.opened)
                  const Text(
                    'If you closed the installer, tap Install update to try again.',
                  ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    if (stage == _Stage.offered)
                      FilledButton(
                        onPressed: () => controller.run('download'),
                        child: const Text('Download update'),
                      ),
                    if (stage == _Stage.permission)
                      FilledButton(
                        onPressed: () => controller.run('permission'),
                        child: const Text('Open Android settings'),
                      ),
                    if (stage == _Stage.ready ||
                        stage == _Stage.permission ||
                        stage == _Stage.opened)
                      FilledButton(
                        onPressed: () => controller.run('install'),
                        child: const Text('Install update'),
                      ),
                    if (widget.settings || stage == _Stage.failed)
                      TextButton(
                        onPressed: controller.check,
                        child: const Text('Check for updates'),
                      ),
                  ],
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
