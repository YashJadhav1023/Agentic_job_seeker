import 'package:flutter/widgets.dart';

import '../../notifications/fcm_service.dart';

/// Only the alerts screen listens to device registration progress.
class DeviceRegistrationScope extends InheritedNotifier<FcmController> {
  const DeviceRegistrationScope({
    super.key,
    required FcmController controller,
    required super.child,
  }) : super(notifier: controller);

  static FcmController? maybeOf(BuildContext context) => context
      .dependOnInheritedWidgetOfExactType<DeviceRegistrationScope>()
      ?.notifier;
}
