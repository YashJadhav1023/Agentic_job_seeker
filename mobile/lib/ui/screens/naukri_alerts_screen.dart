import 'package:flutter/material.dart';

import '../widgets/common.dart';
import '../widgets/job_widgets.dart' show openJobPosting;
import '../widgets/nextrole.dart';

// Accept only a whole, direct listing. Never follow a tracking redirect, pass
// query parameters to the browser, or send pasted mail to the server.
final _listing = RegExp(
  r'^https://(?:www\.)?naukri\.com(?::443)?/job-listings-([a-zA-Z0-9_.-]+)-(\d+)/?(?:[?#].*)?$',
);

Map<String, String> naukriAlertLinks(String text) {
  final links = <String, String>{};
  for (final token in text.split(RegExp(r'\s+'))) {
    final match = _listing.firstMatch(
      token
          .replaceFirst(RegExp(r'^[<(\[]'), '')
          .replaceFirst(RegExp(r'[>)\].,]+$'), ''),
    );
    if (match == null) continue;
    final id = match[2]!;
    links.putIfAbsent(
      id,
      () => 'https://www.naukri.com/job-listings-${match[1]}-$id',
    );
  }
  return links;
}

class NaukriAlertsScreen extends StatefulWidget {
  const NaukriAlertsScreen({super.key});

  @override
  State<NaukriAlertsScreen> createState() => _NaukriAlertsScreenState();
}

class _NaukriAlertsScreenState extends State<NaukriAlertsScreen> {
  final _text = TextEditingController();
  Map<String, String> _links = {};

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Naukri alerts')),
    body: SafeArea(
      child: ContentFrame(
        maxWidth: 640,
        child: ListView(
          padding: nrScreenPadding,
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          children: [
            Text(
              'Review links from job alerts',
              style: nrText(context, size: 19, weight: FontWeight.w700),
            ),
            const SizedBox(height: 8),
            const Text(
              'Paste direct job links from your Naukri alert email. NextRole checks them on this device. It won’t save the text or apply for you.',
            ),
            const SizedBox(height: nrBlockGap),
            TextField(
              controller: _text,
              autocorrect: false,
              enableSuggestions: false,
              enableIMEPersonalizedLearning: false,
              minLines: 3,
              maxLines: 5,
              maxLength: 32000,
              decoration: InputDecoration(
                labelText: 'Naukri job links',
                alignLabelWithHint: true,
                counterText: '',
                suffixIcon: _text.text.isEmpty
                    ? null
                    : IconButton(
                        tooltip: 'Clear links',
                        icon: const Icon(Icons.clear),
                        onPressed: () => setState(() {
                          _text.clear();
                          _links = {};
                        }),
                      ),
              ),
              onChanged: (text) =>
                  setState(() => _links = naukriAlertLinks(text)),
            ),
            const SizedBox(height: nrBlockGap),
            if (_links.isEmpty)
              InfoNotice(
                message: _text.text.trim().isEmpty
                    ? 'Use links beginning with https://www.naukri.com/job-listings-'
                    : 'No direct listing found. If your email uses a tracking link, open the job in your browser and copy the listing address.',
              ),
            for (final link in _links.entries)
              Padding(
                padding: const EdgeInsets.only(bottom: nrBlockGap),
                child: NrCard(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        link.value
                            .split('/job-listings-')
                            .last
                            .replaceFirst(RegExp(r'-\d+$'), '')
                            .replaceAll('-', ' '),
                        style: nrText(
                          context,
                          size: 16,
                          weight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text('www.naukri.com · ${link.key}'),
                      const SizedBox(height: 12),
                      FilledButton.icon(
                        onPressed: () => openJobPosting(context, link.value),
                        icon: const Icon(Icons.open_in_new, size: 18),
                        label: const Text('Open job'),
                      ),
                    ],
                  ),
                ),
              ),
          ],
        ),
      ),
    ),
  );
}
