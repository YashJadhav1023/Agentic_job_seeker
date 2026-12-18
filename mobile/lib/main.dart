import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'notifications/firebase_fcm_client.dart';
import 'state/providers.dart';
import 'ui/app.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(
    ProviderScope(
      overrides: [
        fcmClientProvider.overrideWithValue(const FirebaseFcmClient()),
      ],
      child: const JobSeekerApp(),
    ),
  );
}
