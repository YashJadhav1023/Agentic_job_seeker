import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../state/providers.dart';
import '../../models/profile_patch.dart';
import '../theme.dart';
import '../widgets/common.dart';
import '../widgets/lucide_icon.dart';
import '../widgets/multi_item_input.dart';
import '../widgets/nextrole.dart';
import 'site_logins_screen.dart' show WaitingLine;
import 'tool_run_screen.dart' show requireClientFrom;

typedef _FormDraft = ({
  bool liveConfirmed,
  bool autopilotSends,
  bool noApplyLimits,
  String servingNotice,
  String willingToRelocate,
  String workAuth,
  String sponsorship,
  String gender,
  String disability,
  String veteran,
  String jobYearsMode,
  Map<String, String> screeningChoices,
  List<String> texts,
  List<(String, String)> skills,
});

/// One screen at a time; back from any of them returns to the overview.
enum _Page {
  overview,
  master,
  answers,
  contact,
  role,
  pay,
  education,
  links,
  screening,
  yaml,
}

/// A fact job forms ask for often, and where to fill it in.
typedef _Fact = ({
  String label,
  _Page page,
  TextEditingController? field,
  bool filled,
});

/// Singular "1 year" for 1 / 1.0, plural otherwise.
@visibleForTesting
String resumeExperienceLabel(String est, String internNote) {
  final one = est == '1' || est == '1.0';
  return 'Your resume shows about ${one ? '1 year' : '$est years'}$internNote';
}

/// The owner's facts: an overview of what is filled in and what is missing,
/// and one page for each part.
class ProfileEditorScreen extends ConsumerWidget {
  const ProfileEditorScreen({super.key, this.initialSection});

  final String? initialSection;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final client = ref.watch(clientProvider);
    if (client == null) {
      return const Scaffold(
        body: NrPage(
          header: NrHeader(title: 'Profile'),
          children: [
            NotConnectedCard(
              message: 'Connect your server to load and edit your profile.',
            ),
          ],
        ),
      );
    }
    return _ConnectedProfile(
      key: ObjectKey(client),
      initialSection: initialSection,
    );
  }
}

class _ConnectedProfile extends ConsumerStatefulWidget {
  const _ConnectedProfile({super.key, this.initialSection});

  final String? initialSection;

  @override
  ConsumerState<_ConnectedProfile> createState() => _ProfileEditorScreenState();
}

class _ProfileEditorScreenState extends ConsumerState<_ConnectedProfile> {
  static const _savedAnswersKey = ValueKey('saved-answers');
  static const _sendingKey = ValueKey('profile-sending');

  /// The daily limit when the owner turns "No limit" off again.
  static const _usualDailyLimit = 100;

  /// Where the screen opened; leaving it closes the screen.
  late final _Page _entry = widget.initialSection == 'answers'
      ? _Page.answers
      : _Page.overview;
  late _Page _page = _entry;

  /// Opened at one part of the overview; null once it has been shown.
  late GlobalKey? _showFirst = switch (widget.initialSection) {
    'sending' => _sendingAnchor,
    'limits' => _limitsAnchor,
    _ => null,
  };
  final _sendingAnchor = GlobalKey();
  final _limitsAnchor = GlobalKey();
  final _focusNodes = <TextEditingController, FocusNode>{};
  bool _loading = true;
  bool _loadFailed = false;
  Object? _loadError;
  bool _saving = false;
  bool _reloadBeforeSave = false;
  bool _unresolvedSafetyWrite = false;
  final Set<String> _ambiguousSafetyKeys = {};
  bool _syncingResume = false;
  bool _liveConfirmed = false;
  // ON means safety.dry_run_default is false: the scheduled autopilot sends.
  bool _autopilotSends = false;
  // ON means that the saved limits are null: no limit. Missing is not null.
  bool _noApplyLimits = false;
  bool _loadedNoApplyLimits = false;

  /// An older server sends no real application without a number, so there the
  /// switch would stop everything. It also gives its profile no version.
  bool _knowsNoLimit = false;
  final _dailyLimitCtrl = TextEditingController();
  String? _msg;
  bool _isError = false;

  static Map<String, dynamic> _safeMap(dynamic val) {
    if (val is Map) {
      return val.map((k, v) => MapEntry(k.toString(), v));
    }
    return <String, dynamic>{};
  }

  static List<dynamic> _safeList(dynamic val) {
    if (val is List) return val;
    return const [];
  }

  // Raw profile data
  Map<String, dynamic> _profile = {};
  Map<String, dynamic> _initialFormProfile = {};
  _FormDraft? _initialFormDraft;
  final _fieldErrors = <TextEditingController, String>{};
  String _rawYaml = '';
  final _screeningText = <String, TextEditingController>{
    for (final key in [
      'nationality',
      'earliest_start_date',
      'willing_to_travel_percent',
      'how_did_you_hear',
      'languages',
      'reason_for_change',
    ])
      key: TextEditingController(),
  };
  static const _screeningBooleans = <String, String>{
    'can_join_immediately': 'Can join immediately',
    'notice_negotiable': 'Notice period negotiable',
    'shift_ok': 'Willing to work shifts',
    'night_shift_ok': 'Willing to work night shifts',
    'is_18_or_older': '18 years or older',
    'previously_employed_here':
        'Previously employed by hiring company (fallback)',
    'has_valid_passport': 'Have a valid passport',
  };
  final _screeningChoices = <String, String>{};
  final _skillRows = <(TextEditingController, TextEditingController)>[];
  final _retiredSkillRows = <(TextEditingController, TextEditingController)>[];

  // Controllers: Compensation & Notice
  final _currentCtcCtrl = TextEditingController();
  final _expectedCtcCtrl = TextEditingController();
  final _minCtcCtrl = TextEditingController();
  final _noticeDaysCtrl = TextEditingController();
  String _servingNotice = '';
  final _lastWorkingDayCtrl = TextEditingController();

  // Controllers: Role & Experience
  final _currentTitleCtrl = TextEditingController();
  final _currentCompanyCtrl = TextEditingController();
  final _experienceYearsCtrl = TextEditingController();
  final _minJobYearsCtrl = TextEditingController();
  final _maxJobYearsCtrl = TextEditingController();
  String _jobYearsMode = 'legacy'; // 'legacy' | 'auto' | 'range'
  String _initialJobYearsMode = 'legacy';
  Map<String, dynamic>? _resumeExperience;
  bool _prefilledExpFromResume = false;
  final _headlineCtrl = TextEditingController();
  final _keywordsCtrl = TextEditingController();
  final _skillsCtrl = TextEditingController();

  // Controllers: Location & Contact
  final _nameCtrl = TextEditingController();
  final _emailCtrl = TextEditingController();
  final _phoneCtrl = TextEditingController();
  final _cityCtrl = TextEditingController();
  final _stateCtrl = TextEditingController();
  final _countryCtrl = TextEditingController();
  final _postalCodeCtrl = TextEditingController();
  String _willingToRelocate = '';
  final _prefLocationsCtrl = TextEditingController();

  // Controllers: Education & Work Eligibility
  final _degreeCtrl = TextEditingController();
  final _branchCtrl = TextEditingController();
  final _universityCtrl = TextEditingController();
  final _gradYearCtrl = TextEditingController();
  final _gpaCtrl = TextEditingController();
  String _workAuth = '';
  String _sponsorship = '';
  String _gender = '';
  String _disability = '';
  String _veteran = '';

  // Controllers: Links
  final _linkedinCtrl = TextEditingController();
  final _githubCtrl = TextEditingController();
  final _portfolioCtrl = TextEditingController();
  final _coverNoteCtrl = TextEditingController();
  final _masterPromptCtrl = TextEditingController();
  final _briefNoteCtrl = TextEditingController();
  final _previewQuestionCtrl = TextEditingController();

  // Master Profile Prompt state
  bool _generatingMaster = false;
  bool _previewingQa = false;
  List<String> _missingMasterItems = const [];
  Map<String, dynamic>? _previewResult;
  List<Map<String, dynamic>> _learnedAdditions = const [];
  bool _loadingAdditions = false;

  // YAML editor controller
  final _yamlCtrl = TextEditingController();

  // Form QA questions
  List<dynamic> _qaList = [];
  bool _loadingQa = false;
  bool _qaBusy = false;
  bool _qaFailed = false;
  Object? _qaError;
  final _openCompanies = <String>{'All companies'};
  final _qaSearchCtrl = TextEditingController();
  String _qaQuery = '';
  String _qaFilter = 'all'; // 'all' | 'unresolved' | 'answered'

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    for (final controller in _screeningText.values) {
      controller.dispose();
    }
    for (final row in [..._skillRows, ..._retiredSkillRows]) {
      row.$1.dispose();
      row.$2.dispose();
    }
    _currentCtcCtrl.dispose();
    _expectedCtcCtrl.dispose();
    _minCtcCtrl.dispose();
    _dailyLimitCtrl.dispose();
    _noticeDaysCtrl.dispose();
    _lastWorkingDayCtrl.dispose();
    _currentTitleCtrl.dispose();
    _currentCompanyCtrl.dispose();
    _experienceYearsCtrl.dispose();
    _minJobYearsCtrl.dispose();
    _maxJobYearsCtrl.dispose();
    _headlineCtrl.dispose();
    _keywordsCtrl.dispose();
    _skillsCtrl.dispose();
    _nameCtrl.dispose();
    _emailCtrl.dispose();
    _phoneCtrl.dispose();
    _cityCtrl.dispose();
    _stateCtrl.dispose();
    _countryCtrl.dispose();
    _postalCodeCtrl.dispose();
    _prefLocationsCtrl.dispose();
    _degreeCtrl.dispose();
    _branchCtrl.dispose();
    _universityCtrl.dispose();
    _gradYearCtrl.dispose();
    _gpaCtrl.dispose();
    _linkedinCtrl.dispose();
    _githubCtrl.dispose();
    _portfolioCtrl.dispose();
    _coverNoteCtrl.dispose();
    _masterPromptCtrl.dispose();
    _briefNoteCtrl.dispose();
    _previewQuestionCtrl.dispose();
    _yamlCtrl.dispose();
    _qaSearchCtrl.dispose();
    for (final node in _focusNodes.values) {
      node.dispose();
    }
    super.dispose();
  }

  List<TextEditingController> get _formControllers => [
    ..._screeningText.values,
    _currentCtcCtrl,
    _expectedCtcCtrl,
    _minCtcCtrl,
    _dailyLimitCtrl,
    _noticeDaysCtrl,
    _lastWorkingDayCtrl,
    _currentTitleCtrl,
    _currentCompanyCtrl,
    _experienceYearsCtrl,
    _minJobYearsCtrl,
    _maxJobYearsCtrl,
    _headlineCtrl,
    _keywordsCtrl,
    _skillsCtrl,
    _nameCtrl,
    _emailCtrl,
    _phoneCtrl,
    _cityCtrl,
    _stateCtrl,
    _countryCtrl,
    _postalCodeCtrl,
    _prefLocationsCtrl,
    _degreeCtrl,
    _branchCtrl,
    _universityCtrl,
    _gradYearCtrl,
    _gpaCtrl,
    _linkedinCtrl,
    _githubCtrl,
    _portfolioCtrl,
    _coverNoteCtrl,
    _masterPromptCtrl,
  ];

  _FormDraft _captureFormDraft() => (
    liveConfirmed: _liveConfirmed,
    autopilotSends: _autopilotSends,
    noApplyLimits: _noApplyLimits,
    servingNotice: _servingNotice,
    willingToRelocate: _willingToRelocate,
    workAuth: _workAuth,
    sponsorship: _sponsorship,
    gender: _gender,
    disability: _disability,
    veteran: _veteran,
    jobYearsMode: _jobYearsMode,
    screeningChoices: Map<String, String>.from(_screeningChoices),
    texts: [for (final c in _formControllers) c.text],
    skills: [for (final r in _skillRows) (r.$1.text, r.$2.text)],
  );

  bool _sameSkills(List<(String, String)> a, List<(String, String)> b) {
    if (a.length != b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (a[i].$1 != b[i].$1 || a[i].$2 != b[i].$2) return false;
    }
    return true;
  }

  /// Reapply only the owner's edits relative to [baseline], preserving
  /// concurrent server updates (including safety switches) on untouched fields.
  void _reapplyDraftChanges(
    _FormDraft? baseline,
    _FormDraft draft, {
    Set<String> ambiguousSafetyKeys = const {},
  }) {
    if (baseline == null) return;
    if (draft.liveConfirmed != baseline.liveConfirmed ||
        ambiguousSafetyKeys.contains('confirmed_by_user')) {
      _liveConfirmed = draft.liveConfirmed;
    }
    if (draft.autopilotSends != baseline.autopilotSends ||
        ambiguousSafetyKeys.contains('dry_run_default')) {
      _autopilotSends = draft.autopilotSends;
    }
    if (!_liveConfirmed) _autopilotSends = false;
    if (draft.noApplyLimits != baseline.noApplyLimits) {
      _noApplyLimits = draft.noApplyLimits;
    }
    if (draft.servingNotice != baseline.servingNotice) {
      _servingNotice = draft.servingNotice;
    }
    if (draft.willingToRelocate != baseline.willingToRelocate) {
      _willingToRelocate = draft.willingToRelocate;
    }
    if (draft.workAuth != baseline.workAuth) _workAuth = draft.workAuth;
    if (draft.sponsorship != baseline.sponsorship) {
      _sponsorship = draft.sponsorship;
    }
    if (draft.gender != baseline.gender) _gender = draft.gender;
    if (draft.disability != baseline.disability) {
      _disability = draft.disability;
    }
    if (draft.veteran != baseline.veteran) _veteran = draft.veteran;
    if (draft.jobYearsMode != baseline.jobYearsMode) {
      _jobYearsMode = draft.jobYearsMode;
    }
    final choiceKeys = {
      ...baseline.screeningChoices.keys,
      ...draft.screeningChoices.keys,
    };
    for (final key in choiceKeys) {
      final baseVal = baseline.screeningChoices[key];
      final draftVal = draft.screeningChoices[key];
      if (draftVal != baseVal) {
        if (draftVal == null) {
          _screeningChoices.remove(key);
        } else {
          _screeningChoices[key] = draftVal;
        }
      }
    }
    final controllers = _formControllers;
    for (var i = 0; i < controllers.length; i++) {
      if (draft.texts[i] != baseline.texts[i]) {
        controllers[i].text = draft.texts[i];
      }
    }
    if (!_sameSkills(baseline.skills, draft.skills)) {
      final baseMap = <String, (String, String)>{
        for (final s in baseline.skills) _canonicalSkill(s.$1): s,
      };
      final draftMap = <String, (String, String)>{
        for (final s in draft.skills) _canonicalSkill(s.$1): s,
      };
      final merged = <(String, String)>[];
      final seen = <String>{};
      for (final row in _skillRows) {
        final key = _canonicalSkill(row.$1.text);
        if (baseMap.containsKey(key) && !draftMap.containsKey(key)) {
          continue;
        }
        seen.add(key);
        final updated = draftMap[key];
        if (updated != null && updated != baseMap[key]) {
          merged.add(updated);
        } else {
          merged.add((row.$1.text, row.$2.text));
        }
      }
      for (final s in draft.skills) {
        final key = _canonicalSkill(s.$1);
        if (!seen.contains(key)) {
          seen.add(key);
          merged.add(s);
        }
      }
      _retiredSkillRows.addAll(_skillRows);
      _skillRows.clear();
      for (final skill in merged) {
        _skillRows.add((
          TextEditingController(text: skill.$1),
          TextEditingController(text: skill.$2),
        ));
      }
    }
  }

  void _applyLoadedProfile(Map<String, dynamic> p) {
    _rawYaml = '${p['yaml'] ?? ''}';
    _yamlCtrl.text = _rawYaml;
    _profile = _safeMap(p['profile']);
    _liveConfirmed = _safeMap(_profile['safety'])['confirmed_by_user'] == true;
    _autopilotSends = _safeMap(_profile['safety'])['dry_run_default'] == false;
    // Null means no limit. A missing daily limit blocks real applications.
    _knowsNoLimit = p.containsKey('version');
    final perRun = _safeMap(_safeMap(_profile['autopilot'])['apply_limits']);
    _noApplyLimits = _loadedNoApplyLimits =
        _savedNoDailyLimit && perRun['linkedin'] == null &&
        perRun['naukri'] == null;
    _dailyLimitCtrl.text = _savedDailyLimit?.toString() ?? '';

    // Populate form controllers from profile dictionary safely
    final applicant = _safeMap(_profile['applicant']);
    final comp = _safeMap(_profile['compensation']);
    final exp = _safeMap(_profile['experience']);
    final search = _safeMap(_profile['search']);

    Map<String, dynamic> loc = _safeMap(applicant['location']);
    if (applicant['location'] is String &&
        (applicant['location'] as String).trim().isNotEmpty) {
      loc = {'city': (applicant['location'] as String).trim()};
    }

    Map<String, dynamic> edu = _safeMap(applicant['education']);
    if (applicant['education'] is String &&
        (applicant['education'] as String).trim().isNotEmpty) {
      edu = {'degree': (applicant['education'] as String).trim()};
    }

    // Compensation
    _currentCtcCtrl.text = comp['current_ctc_inr'] != null
        ? '${comp['current_ctc_inr']}'
        : '';
    _expectedCtcCtrl.text = comp['expected_ctc_inr'] != null
        ? '${comp['expected_ctc_inr']}'
        : '';
    _minCtcCtrl.text = comp['min_ctc_inr'] != null
        ? '${comp['min_ctc_inr']}'
        : '';
    _noticeDaysCtrl.text = comp['notice_period_days'] != null
        ? '${comp['notice_period_days']}'
        : '';
    _servingNotice = '${comp['serving_notice'] ?? ''}';
    _lastWorkingDayCtrl.text = '${comp['last_working_day'] ?? ''}';

    // Experience & Role
    _currentTitleCtrl.text = '${exp['current_title'] ?? ''}';
    _currentCompanyCtrl.text = '${exp['current_company'] ?? ''}';
    _experienceYearsCtrl.text = '${applicant['experience_years'] ?? ''}';
    final hasMinJobYears = search.containsKey('min_job_years');
    final hasMaxJobYears = search.containsKey('max_job_years');
    final rawMinJobYears = search['min_job_years'];
    final rawMaxJobYears = search['max_job_years'];
    if (!hasMinJobYears && !hasMaxJobYears) {
      _jobYearsMode = 'legacy';
      _minJobYearsCtrl.text = '';
      _maxJobYearsCtrl.text = '';
    } else if (rawMinJobYears == null && rawMaxJobYears == null) {
      _jobYearsMode = 'auto';
      _minJobYearsCtrl.text = '';
      _maxJobYearsCtrl.text = '';
    } else {
      _jobYearsMode = 'range';
      _minJobYearsCtrl.text = _fmtExpValue(rawMinJobYears);
      _maxJobYearsCtrl.text = _fmtExpValue(rawMaxJobYears);
    }
    _initialJobYearsMode = _jobYearsMode;
    _prefilledExpFromResume = false;
    _headlineCtrl.text = '${applicant['headline'] ?? ''}';
    _keywordsCtrl.text = _safeList(search['keywords'])
        .map((e) => '$e')
        .join(', ');
    _skillsCtrl.text = _safeList(search['skills']).map((e) => '$e').join(', ');

    // Contact & Location
    _nameCtrl.text = '${applicant['name'] ?? ''}';
    _emailCtrl.text = '${applicant['email'] ?? ''}';
    _phoneCtrl.text = '${applicant['phone'] ?? ''}';
    _cityCtrl.text = '${loc['city'] ?? applicant['current_location'] ?? ''}';
    _stateCtrl.text = '${loc['state'] ?? ''}';
    _countryCtrl.text = '${loc['country'] ?? ''}';
    _postalCodeCtrl.text = '${loc['postal_code'] ?? ''}';
    _willingToRelocate = '${applicant['willing_to_relocate'] ?? ''}';
    _prefLocationsCtrl.text = _safeList(search['locations'])
        .map((e) => '$e')
        .join(', ');

    // Education & Eligibility
    _degreeCtrl.text = '${edu['degree'] ?? ''}';
    _branchCtrl.text = '${edu['branch'] ?? ''}';
    _universityCtrl.text = '${edu['university'] ?? ''}';
    _gradYearCtrl.text = '${edu['graduation_year'] ?? ''}';
    _gpaCtrl.text = '${edu['gpa'] ?? ''}';
    _workAuth = '${applicant['work_authorization'] ?? ''}';
    _sponsorship = '${applicant['requires_sponsorship'] ?? ''}';
    _gender = '${applicant['gender'] ?? ''}';
    _disability = '${applicant['disability'] ?? ''}';
    _veteran = '${applicant['veteran'] ?? ''}';

    // Links & Cover
    _linkedinCtrl.text = '${applicant['linkedin'] ?? ''}';
    _githubCtrl.text = '${applicant['github'] ?? ''}';
    _portfolioCtrl.text = '${applicant['portfolio'] ?? ''}';
    _coverNoteCtrl.text = '${applicant['cover_note'] ?? ''}';
    _masterPromptCtrl.text = '${applicant['master_prompt'] ?? ''}';

    final screening = _safeMap(_profile['screening']);
    for (final entry in _screeningText.entries) {
      final value = screening[entry.key];
      entry.value.text = value is List
          ? value.join(', ')
          : (value?.toString() ?? '');
    }
    for (final key in _screeningBooleans.keys) {
      final value =
          screening[key] ??
          (key == 'is_18_or_older' ? applicant['at_least_18'] : null);
      _screeningChoices[key] = value == true
          ? 'Yes'
          : value == false
          ? 'No'
          : '';
    }
    _screeningChoices['work_mode'] = screening['work_mode']?.toString() ?? '';
    _retiredSkillRows.addAll(_skillRows);
    _skillRows.clear();
    for (final entry in _safeMap(screening['skill_years']).entries) {
      _skillRows.add((
        TextEditingController(text: entry.key),
        TextEditingController(text: entry.value.toString()),
      ));
    }
    _initialFormProfile = _buildProfileJson();
    _initialFormDraft = _captureFormDraft();
    _fieldErrors.clear();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _loadFailed = false;
      _msg = null;
      _isError = false;
    });
    try {
      final client = requireClientFrom(ref);
      final p = await client.profile();
      if (!mounted) return;
      _applyLoadedProfile(p);
      _reloadBeforeSave = false;
      _unresolvedSafetyWrite = false;
      _ambiguousSafetyKeys.clear();
      _resumeExperience = null;
      final resumePath =
          '${_safeMap(_profile['applicant'])['resume_path'] ?? ''}'.trim();
      if (resumePath.isNotEmpty) {
        try {
          final rInfo = await client.resumeInfo();
          final exp = _safeMap(rInfo['experience']);
          if (mounted && _fmtExpValue(exp['estimated_years']).isNotEmpty) {
            final est = _fmtExpValue(exp['estimated_years']);
            _resumeExperience = exp;
            if (_experienceYearsCtrl.text.trim().isEmpty) {
              _experienceYearsCtrl.text = est;
              _prefilledExpFromResume = true;
            }
          }
        } catch (_) {
          // Missing or unreadable resume info must never break profile loading.
        }
      }
      // Load QA items
      _loadQa();
    } catch (e) {
      _loadError = e;
      _loadFailed = true;
    } finally {
      if (mounted) {
        setState(() => _loading = false);
        if (_showFirst case final anchor? when !_loadFailed) {
          _showFirst = null;
          WidgetsBinding.instance.addPostFrameCallback((_) {
            final target = anchor.currentContext;
            if (target == null || !target.mounted) return;
            Scrollable.ensureVisible(
              target,
              alignment: .2, // Clear of the header.
              duration: nrMotion(target),
            );
          });
        }
      }
    }
  }

  Future<void> _syncResume() async {
    if (_syncingResume || _saving) return;
    setState(() {
      _syncingResume = true;
      _msg = null;
      _isError = false;
    });
    try {
      final result = await requireClientFrom(ref)
          .call('resume_to_profile', {'apply': false, 'use_llm': true});
      if (!mounted) return;
      if (result.isError) {
        throw FormatException(
          result.error ?? 'Resume suggestions could not be loaded.',
        );
      }
      final suggestion = _safeMap(_safeMap(result.result)['suggestion']);
      final applicant = _safeMap(suggestion['applicant']);
      final search = _safeMap(suggestion['search']);
      final values = <TextEditingController, dynamic>{
        _nameCtrl: applicant['name'],
        _emailCtrl: applicant['email'],
        _phoneCtrl: applicant['phone'],
        _headlineCtrl: applicant['headline'],
        _experienceYearsCtrl: applicant['experience_years'],
        _cityCtrl: applicant['current_location'],
        _linkedinCtrl: applicant['linkedin'],
        _githubCtrl: applicant['github'],
        _skillsCtrl: search['skills'] is List
            ? (search['skills'] as List).join(', ')
            : null,
        _keywordsCtrl: search['keywords'] is List
            ? (search['keywords'] as List).join(', ')
            : null,
      };
      const labels = [
        'Full name',
        'Email address',
        'Phone number',
        'Headline',
        'Years of experience',
        'City',
        'LinkedIn',
        'GitHub',
        'Skills',
        'Target job titles',
      ];
      final accepted = await showDialog<bool>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: const Text('Review resume suggestions'),
          scrollable: true,
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'These are suggestions extracted from your resume. Check them for accuracy. Only empty fields will be filled; saving remains a separate step.',
              ),
              for (final (i, entry) in values.entries.indexed)
                if ('${entry.value ?? ''}'.trim().isNotEmpty) ...[
                  const SizedBox(height: s16),
                  _quiet(
                    entry.key.text.trim().isEmpty
                        ? labels[i]
                        : '${labels[i]} (already filled in, stays as it is)',
                  ),
                  Text(
                    '${entry.value}',
                    style: nrType(dialogContext, NrType.text, strong: true),
                  ),
                ],
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialogContext, true),
              child: const Text('Use in empty fields'),
            ),
          ],
        ),
      );
      if (!mounted || accepted != true) return;
      setState(() {
        for (final entry in values.entries) {
          if (entry.key.text.trim().isEmpty && entry.value != null) {
            entry.key.text = entry.value.toString();
          }
        }
        _msg = 'Suggestions are ready to review. Your server profile has not changed. Save after checking the fields.';
      });
    } catch (error) {
      if (mounted) {
        setState(() {
          _isError = true;
          _msg = 'Resume review failed: $error';
        });
      }
    } finally {
      if (mounted) setState(() => _syncingResume = false);
    }
  }

  /// The number the server has, or null when it has none.
  int? get _savedDailyLimit {
    final raw = _safeMap(_profile['limits'])['max_applies_per_day_total'];
    final number = raw is num ? raw : num.tryParse('$raw');
    return number != null && number.isFinite ? number.toInt() : null;
  }

  /// No limit a day, on purpose. There can still be one for each run.
  bool get _savedNoDailyLimit {
    final limits = _safeMap(_profile['limits']);
    return _knowsNoLimit &&
        limits.containsKey('max_applies_per_day_total') &&
        limits['max_applies_per_day_total'] == null;
  }

  int? get _typedDailyLimit =>
      int.tryParse(_dailyLimitCtrl.text.trim().replaceAll(',', ''));

  /// The owner turned the limit back on, or typed another number.
  bool get _dailyLimitChanged =>
      !_noApplyLimits &&
      (_loadedNoApplyLimits ||
          _dailyLimitCtrl.text.trim() != (_savedDailyLimit?.toString() ?? ''));

  /// Only what the owner changed, with explicit nulls: null is "no limit", and
  /// comparing with a missing value would drop it.
  void _addLimits(Map<String, dynamic> patch) {
    void add(String section, Map<String, dynamic> values) =>
        patch[section] = {..._safeMap(patch[section]), ...values};
    if (_noApplyLimits && !_loadedNoApplyLimits) {
      add('limits', {'max_applies_per_day_total': null});
      add('autopilot', {
        'apply_limits': {'linkedin': null, 'naukri': null},
        // LinkedIn jobs that lead to a company form count here too.
        'career_apply_max_per_day': null,
      });
    } else if (_dailyLimitChanged) {
      add('limits', {'max_applies_per_day_total': _typedDailyLimit});
      final autopilot = _safeMap(_profile['autopilot']);
      // Without its own number for company sites nothing is sent for real.
      const forms = 'career_apply_max_per_day';
      if (autopilot[forms] == null &&
          (_loadedNoApplyLimits ||
              !_knowsNoLimit ||
              !autopilot.containsKey(forms))) {
        add('autopilot', {forms: 40});
      }
    }
  }

  bool _validateInputs() {
    final errors = <TextEditingController, String>{};
    for (final entry in <TextEditingController, String>{
      _currentCtcCtrl: 'Current CTC',
      _expectedCtcCtrl: 'Expected CTC',
      _minCtcCtrl: 'Minimum CTC',
      _noticeDaysCtrl: 'Notice period',
      _gradYearCtrl: 'Graduation year',
    }.entries) {
      try {
        optionalProfileInteger(entry.key.text, entry.value);
      } on FormatException catch (error) {
        errors[entry.key] = error.message;
      }
    }
    try {
      optionalProfileNumber(_experienceYearsCtrl.text, 'Experience');
    } on FormatException catch (error) {
      errors[_experienceYearsCtrl] = error.message;
    }
    void bounded(
      TextEditingController controller,
      String label,
      num max, {
      bool required = false,
    }) {
      final text = controller.text.trim();
      if (text.isEmpty && !required) return;
      final n = num.tryParse(text);
      if (n == null || !n.isFinite || n < 0 || n > max) {
        errors[controller] = '$label must be between 0 and $max.';
      }
    }

    bounded(_experienceYearsCtrl, 'Experience', 50);
    if (_jobYearsMode == 'range') {
      final minVal = num.tryParse(_minJobYearsCtrl.text.trim());
      final maxVal = num.tryParse(_maxJobYearsCtrl.text.trim());
      // The API accepts either bound alone. Two blanks mean Auto on the
      // server, so require an explicit choice instead of silently changing mode.
      bounded(_minJobYearsCtrl, 'Min years', 30);
      bounded(_maxJobYearsCtrl, 'Max years', 30);
      if (_minJobYearsCtrl.text.trim().isEmpty &&
          _maxJobYearsCtrl.text.trim().isEmpty) {
        errors[_minJobYearsCtrl] = 'Enter a limit or choose Auto.';
      }
      if (minVal != null &&
          maxVal != null &&
          minVal.isFinite &&
          maxVal.isFinite &&
          minVal >= 0 &&
          maxVal <= 30 &&
          minVal > maxVal) {
        errors[_minJobYearsCtrl] =
            'Min years cannot be greater than max years.';
      }
    }
    bounded(_noticeDaysCtrl, 'Notice period', 180);
    if (_dailyLimitChanged && (_typedDailyLimit ?? 0) < 1) {
      errors[_dailyLimitCtrl] =
          'Applications per day must be a whole number, 1 or more.';
    }
    bounded(
      _screeningText['willing_to_travel_percent']!,
      'Travel percentage',
      100,
    );
    final date = _screeningText['earliest_start_date']!;
    final dateText = date.text.trim();
    final parsed = DateTime.tryParse(dateText);
    if (dateText.isNotEmpty &&
        (parsed == null ||
            !RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(dateText) ||
            parsed.toIso8601String().substring(0, 10) != dateText)) {
      errors[date] = 'Use a valid YYYY-MM-DD date.';
    }
    final seenSkills = <String>{};
    for (final row in _skillRows) {
      final skill = row.$1.text.trim();
      if (skill.isEmpty ||
          skill.length > 60 ||
          !seenSkills.add(_canonicalSkill(skill))) {
        errors[row.$1] = 'Enter a unique skill name (1-60 characters).';
      }
      bounded(row.$2, 'Skill years', 50, required: true);
    }
    if (_gradYearCtrl.text.trim().isNotEmpty &&
        !RegExp(r'^\d{4}$').hasMatch(_gradYearCtrl.text.trim())) {
      errors[_gradYearCtrl] = 'Use a four-digit year.';
    }
    if (_emailCtrl.text.trim().isNotEmpty &&
        !RegExp(r'^\S+@\S+\.\S+$').hasMatch(_emailCtrl.text.trim())) {
      errors[_emailCtrl] = 'Enter a valid email address.';
    }
    for (final controller in [_linkedinCtrl, _githubCtrl, _portfolioCtrl]) {
      if (controller.text.trim().isEmpty) continue;
      final url = Uri.tryParse(controller.text.trim());
      if (url == null ||
          !const {'http', 'https'}.contains(url.scheme) ||
          url.host.isEmpty) {
        errors[controller] = 'Enter a complete http:// or https:// address.';
      }
    }
    setState(() {
      _fieldErrors
        ..clear()
        ..addAll(errors);
      if (errors.isNotEmpty) {
        _isError = true;
        _msg = errors.values.join(' ');
        // Show the first field to correct.
        if (!errors.keys.any((c) => _pageOfField(c) == _page)) {
          _page = _pageOfField(errors.keys.first);
        }
      }
    });
    return errors.isEmpty;
  }

  Future<void> _loadQa() async {
    if (!mounted) return;
    setState(() {
      _loadingQa = true;
      _qaFailed = false;
    });
    try {
      final client = requireClientFrom(ref);
      final qList = await client.formQuestions(all: true);
      if (mounted) setState(() => _qaList = qList);
    } catch (error) {
      if (mounted) {
        setState(() {
          _qaFailed = true;
          _qaError = error;
          // Older answers stay on screen, so say they may be out of date.
          if (_qaList.isNotEmpty) {
            _isError = true;
            _msg = 'Saved answers could not be refreshed: $error';
          }
        });
      }
    } finally {
      if (mounted) setState(() => _loadingQa = false);
    }
  }

  Map<String, dynamic> _buildProfileJson() {
    int? parseInt(String text) {
      final s = text.trim().replaceAll(',', '').replaceAll('₹', '');
      return int.tryParse(s);
    }

    List<String> parseList(String text) {
      return text
          .split(',')
          .map((e) => e.trim())
          .where((e) => e.isNotEmpty)
          .toList();
    }

    // Merge onto copy of existing profile to preserve unedited sections
    final updated = _safeMap(_profile);

    // Applicant
    final app = _safeMap(updated['applicant']);
    app['name'] = _nameCtrl.text.trim();
    app['email'] = _emailCtrl.text.trim();
    app['phone'] = _phoneCtrl.text.trim();
    app['headline'] = _headlineCtrl.text.trim();
    app['experience_years'] = _experienceYearsCtrl.text.trim();
    app['current_location'] = _cityCtrl.text.trim();
    app['willing_to_relocate'] = _willingToRelocate;
    app['work_authorization'] = _workAuth;
    app['requires_sponsorship'] = _sponsorship;
    app['gender'] = _gender;
    app['disability'] = _disability;
    app['veteran'] = _veteran;
    app['linkedin'] = _linkedinCtrl.text.trim();
    app['github'] = _githubCtrl.text.trim();
    app['portfolio'] = _portfolioCtrl.text.trim();
    app['cover_note'] = _coverNoteCtrl.text.trim();
    app['master_prompt'] = _masterPromptCtrl.text.trim();

    // Location
    final loc = _safeMap(app['location']);
    loc['city'] = _cityCtrl.text.trim();
    loc['state'] = _stateCtrl.text.trim();
    loc['country'] = _countryCtrl.text.trim();
    loc['postal_code'] = _postalCodeCtrl.text.trim();
    app['location'] = loc;

    // Education
    final edu = _safeMap(app['education']);
    edu['degree'] = _degreeCtrl.text.trim();
    edu['branch'] = _branchCtrl.text.trim();
    edu['university'] = _universityCtrl.text.trim();
    edu['graduation_year'] = _gradYearCtrl.text.trim();
    edu['gpa'] = _gpaCtrl.text.trim();
    app['education'] = edu;
    updated['applicant'] = app;

    // Experience
    final exp = _safeMap(updated['experience']);
    exp['current_company'] = _currentCompanyCtrl.text.trim();
    exp['current_title'] = _currentTitleCtrl.text.trim();
    exp['role_label'] = _headlineCtrl.text.trim().isNotEmpty
        ? _headlineCtrl.text.trim()
        : _currentTitleCtrl.text.trim();
    updated['experience'] = exp;

    // Compensation
    final comp = _safeMap(updated['compensation']);
    comp['current_ctc_inr'] = parseInt(_currentCtcCtrl.text);
    comp['expected_ctc_inr'] = parseInt(_expectedCtcCtrl.text);
    comp['min_ctc_inr'] = parseInt(_minCtcCtrl.text);
    comp['notice_period_days'] = parseInt(_noticeDaysCtrl.text);
    comp['serving_notice'] = _servingNotice;
    comp['last_working_day'] = _lastWorkingDayCtrl.text.trim();
    updated['compensation'] = comp;

    // Search
    final search = _safeMap(updated['search']);
    search['keywords'] = parseList(_keywordsCtrl.text);
    search['skills'] = parseList(_skillsCtrl.text);
    search['locations'] = parseList(_prefLocationsCtrl.text);
    if (_jobYearsMode == 'auto') {
      search['min_job_years'] = null;
      search['max_job_years'] = null;
    } else if (_jobYearsMode == 'range') {
      search['min_job_years'] = _parseExpNumber(_minJobYearsCtrl.text);
      search['max_job_years'] = _parseExpNumber(_maxJobYearsCtrl.text);
    }
    updated['search'] = search;

    final safety = _safeMap(updated['safety']);
    safety['confirmed_by_user'] = _liveConfirmed;
    safety['dry_run_default'] = !_autopilotSends;
    updated['safety'] = safety;
    final screening = _safeMap(updated['screening']);
    for (final entry in _screeningText.entries) {
      final value = entry.value.text.trim();
      screening[entry.key] = switch (entry.key) {
        'languages' => parseList(value),
        'willing_to_travel_percent' => num.tryParse(value),
        _ => value.isEmpty ? null : value,
      };
    }
    for (final key in _screeningBooleans.keys) {
      final choice = _screeningChoices[key];
      screening[key] = choice == 'Yes'
          ? true
          : choice == 'No'
          ? false
          : null;
    }
    final mode = _screeningChoices['work_mode'] ?? '';
    screening['work_mode'] = mode.isEmpty ? null : mode;
    screening['skill_years'] = <String, dynamic>{
      for (final row in _skillRows)
        row.$1.text.trim(): num.tryParse(row.$2.text.trim()),
    };
    updated['screening'] = screening;

    return updated;
  }

  Future<void> _changeLivePermission(bool enabled) async {
    if (enabled) {
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          scrollable: true,
          title: const Text('Confirm your application profile'),
          content: const Text(
            'Enable this only after reviewing your resume, contact details, salary and notice period. '
            'Live emails, applications and existing live scheduled tasks can run using this profile when permitted by your settings. '
            'Practice runs still send nothing.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('I confirm'),
            ),
          ],
        ),
      );
      if (confirmed != true || !mounted) return;
    }
    if (mounted) {
      setState(() {
        _liveConfirmed = enabled;
        // Without live confirmation the server refuses live runs, so sending
        // goes back to practice mode; re-enabling it later asks again.
        if (!enabled) _autopilotSends = false;
      });
    }
  }

  Future<void> _changeAutopilotSends(bool enabled) async {
    if (enabled) {
      final hours = _safeMap(_profile['autopilot'])['schedule_every_hours'];
      final cap = _typedDailyLimit;
      final every = hours is num && hours > 0
          ? 'every ${hours == hours.roundToDouble() ? hours.toInt() : hours} hours'
          : 'at their set times';
      final limit = _noApplyLimits || (_savedNoDailyLimit && cap == null)
          ? 'with no daily limit'
          : cap != null
          ? 'up to your daily limit of $cap'
          : 'up to your daily limit';
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          scrollable: true,
          title: const Text('Send real applications?'),
          content: Text(
            'Scheduled runs will send real applications $every, $limit. '
            'This changes your shared default, so scheduled emails and '
            'scheduled application alarms that use the default also become real. '
            'You can stop it any time with the Automatic mode switch on Home.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Turn on sending'),
            ),
          ],
        ),
      );
      if (confirmed != true || !mounted) return;
    }
    if (mounted) setState(() => _autopilotSends = enabled);
  }

  Future<void> _saveForm() async {
    if (_saving || !_validateInputs()) return;
    setState(() {
      _saving = true;
      _msg = null;
      _isError = false;
    });
    var sentSafetyKeys = <String>{};
    try {
      // Always on top of what the server has now: it learns skills and answers
      // while this page is open, and only what was changed here may be written.
      final fresh = await requireClientFrom(ref).profile();
      if (!mounted) return;
      final draft = _captureFormDraft();
      final baseline = _initialFormDraft;
      final ambiguous = Set<String>.from(_ambiguousSafetyKeys);
      _applyLoadedProfile(fresh);
      _reapplyDraftChanges(baseline, draft, ambiguousSafetyKeys: ambiguous);
      _reloadBeforeSave = false;
      _unresolvedSafetyWrite = false;
      _ambiguousSafetyKeys.clear();
      final patch = changedProfileFields(
        _initialFormProfile,
        _buildProfileJson(),
      );
      _addLimits(patch);
      if (_jobYearsMode == 'auto' && _initialJobYearsMode == 'legacy') {
        final sp = _safeMap(patch['search']);
        sp['min_job_years'] = null;
        sp['max_job_years'] = null;
        patch['search'] = sp;
      }
      if (patch.isEmpty) {
        ref.invalidate(statusProvider);
        ref.invalidate(profileProvider);
        if (!mounted) return;
        setState(() {
          // Only spacing or number style differed from what is saved.
          _initialFormDraft = _captureFormDraft();
          _isError = false;
          _msg = 'No profile changes to save.';
        });
        return;
      }
      final safetyPatch = patch['safety'];
      sentSafetyKeys = safetyPatch is Map
          ? safetyPatch.keys.map((k) => '$k').toSet()
          : <String>{};
      final response = await requireClientFrom(ref)
          .patchProfile(patch, version: fresh['version']);
      if (!mounted) return;
      final missing = response['missing_profile_fields'] as List? ?? const [];
      final recheck = _safeMap(response['experience_recheck']);
      final restored = (recheck['restored'] as num?)?.toInt() ?? 0;
      final skipped = (recheck['skipped'] as num?)?.toInt() ?? 0;
      final recheckNote = (restored > 0 || skipped > 0)
          ? ' Jobs updated: $restored brought back, $skipped skipped.'
          : '';
      ref.invalidate(statusProvider);
      ref.invalidate(profileProvider);
      await _load();
      if (!mounted) return;
      setState(() {
        _isError = false;
        _msg = missing.isEmpty
            ? 'Profile changes saved.$recheckNote Review each application before submitting.'
            : 'Changes saved.$recheckNote Still needed: ${missing.map((f) => profileFieldName('$f')).join(', ')}.';
      });
    } catch (error) {
      _reloadBeforeSave = true;
      if (sentSafetyKeys.isNotEmpty) {
        _unresolvedSafetyWrite = true;
        _ambiguousSafetyKeys.addAll(sentSafetyKeys);
      }
      if (mounted) {
        setState(() {
          _isError = true;
          _msg = _unresolvedSafetyWrite
              ? 'Save failed (server safety setting may have changed): $error'
              : 'Save failed: $error';
        });
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _saveRawYaml() async {
    if (_saving) return;
    setState(() {
      _saving = true;
      _msg = null;
      _isError = false;
    });
    try {
      final client = requireClientFrom(ref);
      // The whole file is replaced, so an old copy would undo what changed
      // since, also practice mode.
      final fresh = await client.profile();
      if (!mounted) return;
      final now = '${fresh['yaml'] ?? ''}';
      // The same text: this file was saved and only the reply was lost.
      if (now != _rawYaml && now != _yamlCtrl.text) {
        setState(() {
          _isError = true;
          _msg = 'The file was not saved. It changed on your server after you opened it. Copy your change, use "Save form changes and reload this file" below, then make it again.';
        });
        return;
      }
      final res = await client.saveProfile(
        _yamlCtrl.text,
        version: fresh['version'],
      );
      if (!mounted) return;
      final miss = (res['missing_profile_fields'] as List?) ?? const [];
      setState(() {
        _isError = false;
        _msg = miss.isEmpty
            ? 'Profile file saved.'
            : 'Saved. Still needed: ${miss.map((f) => profileFieldName('$f')).join(', ')}.';
      });
      ref.invalidate(statusProvider);
      await _load();
    } catch (e) {
      _reloadBeforeSave = true;
      _unresolvedSafetyWrite = true;
      if (!mounted) return;
      setState(() {
        _isError = true;
        _msg = 'The file was not saved: $e';
      });
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  void _showAddCustomQaModal() {
    showNrSheet<void>(
      context,
      builder: (_) => _AddCustomQaSheet(
        onSave: (question, answer) async {
          final saved = await requireClientFrom(ref)
              .addCustomFormQuestion(question, answer);
          if (!saved) throw StateError('The answer was not saved.');
          if (!mounted) return;
          ref.invalidate(memoryVaultProvider);
          await _loadQa();
          if (mounted) {
            ScaffoldMessenger.of(context)
                .showSnackBar(const SnackBar(content: Text('Answer saved')));
          }
        },
        onError: (error) {
          if (mounted) {
            ScaffoldMessenger.of(context)
                .showSnackBar(SnackBar(content: Text('Failed: $error')));
          }
        },
      ),
    );
  }

  // ---------------------------------------------------------------------
  // Pages

  void _open(_Page page, {TextEditingController? focus}) {
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() {
      _page = page;
      if (!_isError) _msg = null;
    });
    if (page == _Page.master) _loadAdditions();
    if (focus == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _focusFor(focus).requestFocus();
    });
  }

  /// Something typed here that the server does not have yet. The years the app
  /// read from the resume by itself do not count: they come back.
  bool get _wouldLose =>
      !_loadFailed &&
      (_editedBesides(_prefilledExpFromResume ? _experienceYearsCtrl : null) ||
          _yamlCtrl.text != _rawYaml);

  /// The page keeps what was typed only while it is open.
  Future<void> _askToLeave() async {
    final leave = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        scrollable: true,
        title: const Text('Leave without saving?'),
        content: const Text('Your changes are not saved and would be lost.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Leave'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Keep editing'),
          ),
        ],
      ),
    );
    if (leave == true && mounted) Navigator.of(context).pop();
  }

  void _back() {
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() => _page = _entry);
  }

  FocusNode _focusFor(TextEditingController controller) =>
      _focusNodes.putIfAbsent(controller, FocusNode.new);

  bool get _hasUnsavedEdits => _editedBesides(null);

  bool _editedBesides(TextEditingController? skip) {
    final before = _initialFormDraft;
    if (before == null) return false;
    final skipped = skip == null ? -1 : _formControllers.indexOf(skip);
    List<String> texts(_FormDraft d) => [
      for (var i = 0; i < d.texts.length; i++)
        if (i != skipped) d.texts[i],
    ];
    final now = _captureFormDraft();
    return before.liveConfirmed != now.liveConfirmed ||
        before.autopilotSends != now.autopilotSends ||
        before.noApplyLimits != now.noApplyLimits ||
        before.servingNotice != now.servingNotice ||
        before.willingToRelocate != now.willingToRelocate ||
        before.workAuth != now.workAuth ||
        before.sponsorship != now.sponsorship ||
        before.gender != now.gender ||
        before.disability != now.disability ||
        before.veteran != now.veteran ||
        before.jobYearsMode != now.jobYearsMode ||
        !mapEquals(before.screeningChoices, now.screeningChoices) ||
        !listEquals(texts(before), texts(now)) ||
        !_sameSkills(before.skills, now.skills);
  }

  /// After a failed save the server may hold something else, so Save stays
  /// available even when the form looks unchanged.
  bool get _canSave =>
      _hasUnsavedEdits || _reloadBeforeSave || _unresolvedSafetyWrite;

  /// The facts job forms ask for most. Counted from what is in the form, so
  /// the figure moves as the owner types.
  List<_Fact> get _facts {
    _Fact text(String label, _Page page, TextEditingController c) =>
        (label: label, page: page, field: c, filled: c.text.trim().isNotEmpty);
    return [
      text('Master profile', _Page.master, _masterPromptCtrl),
      text('Full name', _Page.contact, _nameCtrl),
      text('Email address', _Page.contact, _emailCtrl),
      text('Phone number', _Page.contact, _phoneCtrl),
      text('City', _Page.contact, _cityCtrl),
      text('Current job title', _Page.role, _currentTitleCtrl),
      text('Years of experience', _Page.role, _experienceYearsCtrl),
      text('Target job titles', _Page.role, _keywordsCtrl),
      text('Skills', _Page.role, _skillsCtrl),
      text('Preferred locations', _Page.contact, _prefLocationsCtrl),
      text('Current pay', _Page.pay, _currentCtcCtrl),
      text('Expected pay', _Page.pay, _expectedCtcCtrl),
      text('Notice period', _Page.pay, _noticeDaysCtrl),
      text('Degree', _Page.education, _degreeCtrl),
      (
        label: 'Right to work',
        page: _Page.education,
        field: null,
        filled: _workAuth.isNotEmpty,
      ),
    ];
  }

  _Page _pageOfField(TextEditingController c) {
    if (c == _masterPromptCtrl) return _Page.master;
    if (c == _dailyLimitCtrl) return _Page.overview;
    if (_screeningText.values.contains(c) ||
        _skillRows.any((r) => r.$1 == c || r.$2 == c)) {
      return _Page.screening;
    }
    if ([
      _currentCtcCtrl,
      _expectedCtcCtrl,
      _minCtcCtrl,
      _noticeDaysCtrl,
      _lastWorkingDayCtrl,
    ].contains(c)) {
      return _Page.pay;
    }
    if ([
      _degreeCtrl,
      _branchCtrl,
      _universityCtrl,
      _gradYearCtrl,
      _gpaCtrl,
    ].contains(c)) {
      return _Page.education;
    }
    if ([
      _linkedinCtrl,
      _githubCtrl,
      _portfolioCtrl,
      _coverNoteCtrl,
    ].contains(c)) {
      return _Page.links;
    }
    if ([
      _nameCtrl,
      _emailCtrl,
      _phoneCtrl,
      _cityCtrl,
      _stateCtrl,
      _countryCtrl,
      _postalCodeCtrl,
      _prefLocationsCtrl,
    ].contains(c)) {
      return _Page.contact;
    }
    return _Page.role;
  }

  Future<void> _refresh() async {
    if (_hasUnsavedEdits || _yamlCtrl.text != _rawYaml) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Save your changes before refreshing.')),
      );
      return;
    }
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final sub = _page != _entry;
    final edits = Listenable.merge([
      ..._formControllers,
      _yamlCtrl,
      for (final r in _skillRows) ...[r.$1, r.$2],
    ]);
    return ListenableBuilder(
      listenable: edits,
      builder: (context, page) => PopScope(
        canPop: !sub && !_wouldLose,
        onPopInvokedWithResult: (didPop, _) {
          if (didPop) return;
          if (_page != _entry) {
            _back();
          } else {
            _askToLeave();
          }
        },
        child: page!,
      ),
      child: Scaffold(
        extendBody: true,
        body: NrPage(
          key: ValueKey(_page),
          header: NrHeader(
            title: _pageTitle(_page),
            onBack: sub ? _back : null,
            actions: [
              if (_page == _Page.answers && !_loading && !_loadFailed)
                NrIconButton(
                  key: const ValueKey('add-saved-answer'),
                  icon: 'plus',
                  tooltip: 'Add an answer',
                  onPressed: _showAddCustomQaModal,
                ),
            ],
          ),
          onRefresh: _loadFailed
              ? null
              : switch (_page) {
                  _Page.overview => _refresh,
                  _Page.answers => _loadQa,
                  _ => null,
                },
          children: _loadFailed
              ? [
                  ErrorPanel(
                    error: _loadError ?? 'Could not load your profile.',
                    onRetry: _load,
                  ),
                ]
              : _loading && _initialFormDraft == null
              ? const [
                  NrSkeleton(height: 72, radius: AppTheme.radiusObject),
                  SizedBox(height: nrBlockGap),
                  NrSkeletonList(padding: EdgeInsets.zero),
                ]
              : _page == _Page.answers
              ? _answersPage()
              : [
                  // One block, so that every field is there to be focused.
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: _fields(),
                  ),
                ],
        ),
        bottomNavigationBar: _loadFailed || _initialFormDraft == null
            ? null
            : ListenableBuilder(
                listenable: edits,
                builder: (context, _) => Padding(
                  // Above the keyboard.
                  padding: MediaQuery.viewInsetsOf(context),
                  child: _saveBar(),
                ),
              ),
      ),
    );
  }

  static String _pageTitle(_Page page) => switch (page) {
    _Page.overview => 'Profile',
    _Page.master => 'Master profile',
    _Page.answers => 'Saved form answers',
    _Page.contact => 'Contact and location',
    _Page.role => 'Role and experience',
    _Page.pay => 'Pay and notice period',
    _Page.education => 'Education and eligibility',
    _Page.links => 'Links and cover note',
    _Page.screening => 'Screening answers',
    _Page.yaml => 'Raw profile file',
  };

  List<Widget> _fields() => switch (_page) {
    _Page.overview => _overview(),
    _Page.answers => const [],
    _Page.master => _masterFields(),
    _Page.contact => _contactFields(),
    _Page.role => _roleFields(),
    _Page.pay => _payFields(),
    _Page.education => _educationFields(),
    _Page.links => _linkFields(),
    _Page.screening => _screeningFields(),
    _Page.yaml => _yamlFields(),
  };

  /// Pinned result and Save. Absent while there is nothing to say or save.
  Widget _saveBar() {
    // Answers and the raw file are saved from their own pages.
    final unsaved = _canSave && _page != _Page.answers && _page != _Page.yaml;
    final msg = _msg;
    final show = unsaved || _saving || msg != null;
    final ink = _isError ? AppTheme.errorOf(context) : AppTheme.textOf(context);
    return AnimatedSize(
      duration: nrMotion(context),
      curve: Curves.easeOutCubic,
      alignment: Alignment.topCenter,
      child: !show
          ? const SizedBox(width: double.infinity)
          : NrActionBar(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (msg != null)
                    Semantics(
                      liveRegion: true,
                      child: Row(
                        children: [
                          LucideIcon(
                            _isError ? 'circle-alert' : 'info',
                            size: s24,
                            color: ink,
                          ),
                          const SizedBox(width: s8),
                          Expanded(
                            child: Text(
                              msg,
                              style: nrType(
                                context,
                                NrType.text,
                                strong: true,
                                color: ink,
                              ),
                            ),
                          ),
                          NrIconButton(
                            icon: 'x',
                            tooltip: 'Dismiss',
                            onPressed: () => setState(() => _msg = null),
                          ),
                        ],
                      ),
                    ),
                  if (msg == null &&
                      _prefilledExpFromResume &&
                      _page == _Page.overview)
                    Padding(
                      padding: const EdgeInsets.only(bottom: s8),
                      child: Text(
                        'Years of experience came from your resume. Save to keep it.',
                        style: nrType(context, NrType.small),
                      ),
                    ),
                  if (msg != null && (unsaved || _saving))
                    const SizedBox(height: s8),
                  if (unsaved || _saving)
                    NrButton(
                      key: const ValueKey('save-profile'),
                      label: _saving ? 'Saving' : 'Save profile',
                      busy: _saving,
                      onPressed: _loading || _syncingResume ? null : _saveForm,
                    ),
                ],
              ),
            ),
    );
  }

  // ---------------------------------------------------------------------
  // Overview

  List<Widget> _overview() {
    final facts = _facts;
    final missing = facts.where((f) => !f.filled).toList();
    final waiting = _waitingQuestions.length;
    final prompt = _masterPromptCtrl.text.trim();
    final described = prompt.isNotEmpty;
    return [
      if (missing.isEmpty)
        NrGroup(
          children: [
            NrListRow(
              leading: NrIconTile(
                'circle-check',
                bare: true,
                foreground: AppTheme.successOf(context),
              ),
              title: 'All ${facts.length} details filled in',
              subtitle: _nameCtrl.text.trim(),
            ),
          ],
        )
      else
        _missingBlock(missing, facts.length),
      const SizedBox(height: nrBlockGap),
      NrGroup(
        dividerIndent: _rowIndent,
        children: [
          NrListRow(
            key: const ValueKey('master-profile-prompt'),
            icon: 'square-pen',
            tint: NrTint.profile,
            title: 'Master profile',
            subtitle: described ? prompt : 'Describe your experience, skills and preferences once. The agent answers questions and writes emails from it.',
            // The owner's own text, whole on its page.
            subtitleMaxLines: described ? 2 : null,
            onTap: () => _open(_Page.master),
          ),
          _navRow(
            key: _savedAnswersKey,
            icon: 'brain',
            title: 'Saved form answers',
            subtitle: _qaFailed
                ? 'Could not be loaded. Open to try again.'
                : _loadingQa && _qaList.isEmpty
                ? 'Loading your answers'
                : _qaList.isEmpty
                ? 'Answer a question once and it is reused.'
                : '${_qaList.length - waiting} answered',
            need: waiting == 0 ? null : '$waiting waiting',
            onTap: () => _open(_Page.answers),
          ),
        ],
      ),
      KeyedSubtree(key: _sendingAnchor, child: _sendingBlock()),
      KeyedSubtree(key: _limitsAnchor, child: _limitsBlock()),
      NrSection(
        title: 'Your details',
        child: NrGroup(
          dividerIndent: _rowIndent,
          children: [
            for (final page in const [
              _Page.contact,
              _Page.role,
              _Page.pay,
              _Page.education,
              _Page.links,
              _Page.screening,
            ])
              _detailRow(page, missing.where((f) => f.page == page).length),
          ],
        ),
      ),
      const SizedBox(height: nrBlockGap),
      NrButton(
        label: _syncingResume
            ? 'Reading your resume'
            : 'Review suggestions from resume',
        kind: NrButtonKind.tonal,
        busy: _syncingResume,
        onPressed: _loading || _saving ? null : _syncResume,
      ),
      const SizedBox(height: nrBlockGap),
      NrGroup(
        children: [
          NrListRow(
            key: const ValueKey('advanced-profile-details'),
            icon: 'sliders-horizontal',
            title: 'Advanced',
            subtitle: 'Edit the raw profile file',
            onTap: () => _open(_Page.yaml),
          ),
        ],
      ),
    ];
  }

  /// Start of the words in a row with a tile.
  double get _rowIndent => nrVeryLargeText(context) ? s16 : 72;

  Widget _sendingBlock() => NrSection(
    key: _sendingKey,
    title: 'Sending for real',
    child: NrGroup(
      children: [
        NrSwitchRow(
          title: 'Enable live emails and applications',
          subtitle: _liveConfirmed != _initialFormDraft?.liveConfirmed
              ? 'Save your profile to turn this ${_liveConfirmed ? 'on' : 'off'}.'
              : _liveConfirmed
              ? 'On. The agent may send for real.'
              : 'Off. Nothing real is sent. Check your details first.',
          value: _liveConfirmed,
          onChanged: _saving || _loading ? null : _changeLivePermission,
        ),
        NrSwitchRow(
          title: 'Scheduled runs send real applications',
          subtitle: !_liveConfirmed
              ? 'Turn on live emails and applications first.'
              : _autopilotSends != _initialFormDraft?.autopilotSends
              ? 'Save your profile to turn this ${_autopilotSends ? 'on' : 'off'}.'
              : _autopilotSends
              ? 'On. Scheduled runs apply for real.'
              : 'Practice mode. Scheduled runs send nothing.',
          value: _autopilotSends,
          onChanged: _saving || _loading || !_liveConfirmed
              ? null
              : _changeAutopilotSends,
        ),
      ],
    ),
  );

  void _changeNoLimit(bool on) => setState(() {
    _noApplyLimits = on;
    _fieldErrors.remove(_dailyLimitCtrl);
    if (on) {
      _dailyLimitCtrl.text = _savedDailyLimit?.toString() ?? '';
    } else if (_dailyLimitCtrl.text.trim().isEmpty && _loadedNoApplyLimits) {
      _dailyLimitCtrl.text = '$_usualDailyLimit';
    }
  });

  Widget _limitsBlock() {
    final cap = _typedDailyLimit;
    final forms = _safeMap(_profile['autopilot'])['career_apply_max_per_day'];
    final changed = _noApplyLimits != _loadedNoApplyLimits;
    return NrSection(
      key: const ValueKey('profile-limits'),
      title: 'Daily limit',
      child: NrGroup(
        children: [
          if (_knowsNoLimit)
            NrSwitchRow(
              title: 'No limit on applications',
              subtitle: changed
                  ? 'Save your profile to turn this ${_noApplyLimits ? 'on' : 'off'}.'
                  : _noApplyLimits
                  ? 'On. Every ready LinkedIn and Naukri job is tried, with a short wait between jobs. The sites can still set their own limits.'
                  : _savedNoDailyLimit
                  ? 'Off. There is no limit a day, but one for each run. Turn this on to remove that too.'
                  : _savedDailyLimit == null
                  ? 'Off. No daily limit is set yet, so real applications do not start. Enter a number.'
                  : 'Off. At most $_savedDailyLimit applications a day.',
              value: _noApplyLimits,
              onChanged: _saving || _loading ? null : _changeNoLimit,
            ),
          if (!_noApplyLimits)
            Padding(
              padding: const EdgeInsets.all(s16),
              child: _buildTextField(
                controller: _dailyLimitCtrl,
                label: 'Applications per day',
                hint: 'Such as $_usualDailyLimit',
                helperText:
                    !changed && forms is num && cap != null && forms < cap
                    ? 'At most ${forms.toInt()} of these on company sites.'
                    : !_knowsNoLimit && cap == null
                    ? 'Real applications do not start without a number.'
                    : null,
                keyboardType: TextInputType.number,
                onChanged: (_) => setState(() {}),
              ),
            ),
        ],
      ),
    );
  }

  Widget _missingBlock(List<_Fact> missing, int total) {
    const shown = 6;
    final first = missing.first;
    final rest = missing.length - shown;
    // A resume fills most of a nearly empty profile faster than typing.
    final useResume =
        missing.length > shown &&
        '${_safeMap(_profile['applicant'])['resume_path'] ?? ''}'
            .trim()
            .isNotEmpty;
    return NrNeedsYou(
      title: missing.length == 1
          ? '1 detail is missing'
          : '${missing.length} details are missing',
      titleType: NrType.title,
      // Save profile is the filled button while there is something to save.
      quiet: _canSave || _saving,
      message:
          '${total - missing.length} of $total filled in. Job forms often ask for these.',
      actionLabel: useResume
          ? 'Fill in from my resume'
          : 'Add ${first.label.toLowerCase()}',
      busy: useResume && _syncingResume,
      onAction: useResume
          ? _syncResume
          : () => _open(first.page, focus: first.field),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ExcludeSemantics(
            child: NrProgressBar(value: (total - missing.length) / total),
          ),
          const SizedBox(height: s8),
          Wrap(
            spacing: s8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              for (final fact in missing.take(shown))
                ActionChip(
                  label: Text(fact.label),
                  backgroundColor: AppTheme.surfaceOf(context),
                  labelStyle: nrType(context, NrType.text, strong: true),
                  onPressed: () => _open(fact.page, focus: fact.field),
                ),
              if (rest > 0)
                Text('and $rest more', style: nrType(context, NrType.text)),
            ],
          ),
        ],
      ),
    );
  }

  Widget _navRow({
    Key? key,
    required String icon,
    required String title,
    required String subtitle,
    required VoidCallback onTap,
    String? need,
  }) {
    return NrListRow(
      key: key,
      icon: icon,
      tint: NrTint.profile,
      title: title,
      subtitle: need == null ? subtitle : null,
      lines: [if (need != null) WaitingLine('$subtitle, ', need)],
      onTap: onTap,
    );
  }

  Widget _detailRow(_Page page, int missing) {
    String joined(List<String> parts, String empty) {
      final used = parts.where((p) => p.trim().isNotEmpty).toList();
      return used.isEmpty ? empty : used.join(', ');
    }

    final years = _experienceYearsCtrl.text.trim();
    final notice = _noticeDaysCtrl.text.trim();
    final pay = _payInWords(_expectedCtcCtrl.text);
    final (icon, subtitle) = switch (page) {
      _Page.contact => (
        'map-pin',
        joined([
          _cityCtrl.text.trim(),
          _phoneCtrl.text.trim(),
        ], 'Name, email, phone and where you want to work'),
      ),
      _Page.role => (
        'briefcase',
        joined([
          _currentTitleCtrl.text.trim(),
          if (years.isNotEmpty) '$years ${years == '1' ? 'year' : 'years'}',
        ], 'Your job now, your years and the roles you want'),
      ),
      _Page.pay => (
        'calendar-clock',
        joined([
          if (pay != null) 'Wants $pay',
          if (notice.isNotEmpty) '$notice days notice',
        ], 'Current and expected pay, and notice days'),
      ),
      _Page.education => (
        'bookmark',
        joined([
          _degreeCtrl.text.trim(),
          _universityCtrl.text.trim(),
        ], 'Degree, right to work and optional answers'),
      ),
      _Page.links => (
        'link',
        joined([
          if (_linkedinCtrl.text.trim().isNotEmpty) 'LinkedIn',
          if (_githubCtrl.text.trim().isNotEmpty) 'GitHub',
          if (_portfolioCtrl.text.trim().isNotEmpty) 'Website',
          if (_coverNoteCtrl.text.trim().isNotEmpty) 'Cover note',
        ], 'LinkedIn, GitHub, website and cover note'),
      ),
      _ => ('list-checks', '$_screeningAnswered of $_screeningTotal answered'),
    };
    return _navRow(
      key: page == _Page.screening ? const ValueKey('screening-answers') : null,
      icon: icon,
      title: _pageTitle(page),
      subtitle: subtitle,
      need: missing == 0 ? null : '$missing missing',
      onTap: () => _open(page),
    );
  }

  int get _screeningTotal =>
      _screeningText.length + _screeningBooleans.length + 1;

  int get _screeningAnswered =>
      _screeningText.values.where((c) => c.text.trim().isNotEmpty).length +
      _screeningChoices.values.where((v) => v.isNotEmpty).length;

  // ---------------------------------------------------------------------
  // Detail pages

  static const _gap = SizedBox(height: s16);

  List<Widget> _payFields() => [
    _buildTextField(
      controller: _currentCtcCtrl,
      label: 'Current CTC (INR)',
      hint: 'e.g. 600000',
      helperText: _yearly(_currentCtcCtrl.text),
      keyboardType: TextInputType.number,
      onChanged: (_) => setState(() {}),
    ),
    _gap,
    _buildTextField(
      controller: _expectedCtcCtrl,
      label: 'Expected CTC (INR)',
      hint: 'e.g. 1200000',
      helperText: _yearly(_expectedCtcCtrl.text),
      keyboardType: TextInputType.number,
      onChanged: (_) => setState(() {}),
    ),
    _gap,
    _buildTextField(
      controller: _minCtcCtrl,
      label: 'Minimum CTC (INR)',
      hint: 'e.g. 900000',
      helperText: _yearly(_minCtcCtrl.text),
      keyboardType: TextInputType.number,
      onChanged: (_) => setState(() {}),
    ),
    _gap,
    _buildTextField(
      controller: _noticeDaysCtrl,
      label: 'Notice period (days)',
      hint: 'e.g. 15, 30, 60, 90',
      keyboardType: TextInputType.number,
    ),
    const SizedBox(height: s24),
    _buildChoice(
      label: 'Currently serving notice?',
      value: _servingNotice,
      items: const ['No', 'Yes', 'Immediate'],
      onChanged: (v) => setState(() => _servingNotice = v),
    ),
    _gap,
    _buildTextField(
      controller: _lastWorkingDayCtrl,
      label: 'Last working day',
      helperText: 'Leave empty if you have not resigned.',
      hint: 'YYYY-MM-DD',
      pickDate: true,
    ),
  ];

  List<Widget> _roleFields() => [
    _ResponsiveFields(
      children: [
        Expanded(
          child: _buildTextField(
            controller: _currentTitleCtrl,
            label: 'Current job title',
            hint: 'e.g. DevOps Engineer',
          ),
        ),
        const SizedBox(width: s16),
        Expanded(
          child: _buildTextField(
            controller: _currentCompanyCtrl,
            label: 'Current company',
            hint: 'e.g. Acme Tech',
          ),
        ),
      ],
    ),
    _gap,
    _buildTextField(
      controller: _experienceYearsCtrl,
      label: 'Total experience (years)',
      hint: 'e.g. 2.5',
      keyboardType: const TextInputType.numberWithOptions(decimal: true),
      onChanged: (_) => setState(() => _prefilledExpFromResume = false),
    ),
    ..._buildResumeExperienceHint(context),
    _gap,
    _buildTextField(
      controller: _headlineCtrl,
      label: 'Professional headline',
      hint: 'e.g. DevOps & Cloud Engineer',
    ),
    _heading('Jobs you want'),
    _buildTextField(
      controller: _keywordsCtrl,
      label: 'Target job titles',
      hint: 'DevOps Engineer, Cloud Engineer, SRE',
      helperText: 'Searched on LinkedIn, Naukri and company sites. Separate with commas.',
      maxLines: 4,
      minLines: 1,
    ),
    _gap,
    _buildTextField(
      controller: _skillsCtrl,
      label: 'Core skills',
      hint: 'AWS, Docker, Kubernetes, Terraform',
      helperText:
          'Used to work out how well a job matches you. Separate with commas.',
      maxLines: 6,
      minLines: 1,
    ),
    const SizedBox(height: s24),
    _buildJobYearsSection(context),
  ];

  List<Widget> _contactFields() => [
    _buildTextField(
      controller: _nameCtrl,
      label: 'Full name',
      hint: 'As on your resume',
      keyboardType: TextInputType.name,
    ),
    _gap,
    _buildTextField(
      controller: _emailCtrl,
      label: 'Email address',
      hint: 'you@example.com',
      keyboardType: TextInputType.emailAddress,
    ),
    _gap,
    _buildTextField(
      controller: _phoneCtrl,
      label: 'Phone number',
      hint: '+91 9876543210',
      keyboardType: TextInputType.phone,
    ),
    _heading('Where you live'),
    _ResponsiveFields(
      children: [
        Expanded(
          child: _buildTextField(
            controller: _cityCtrl,
            label: 'City',
            hint: 'Your city',
          ),
        ),
        const SizedBox(width: s16),
        Expanded(
          child: _buildTextField(
            controller: _stateCtrl,
            label: 'State',
            hint: 'State or region',
          ),
        ),
      ],
    ),
    _gap,
    _ResponsiveFields(
      children: [
        Expanded(
          child: _buildTextField(
            controller: _countryCtrl,
            label: 'Country',
            hint: 'Your country',
          ),
        ),
        const SizedBox(width: s16),
        Expanded(
          child: _buildTextField(
            controller: _postalCodeCtrl,
            label: 'Postal code',
            hint: 'Postal or ZIP code',
          ),
        ),
      ],
    ),
    _heading('Where you want to work'),
    _buildTextField(
      controller: _prefLocationsCtrl,
      label: 'Preferred locations',
      hint: 'Pune, Bengaluru, Remote',
      helperText: 'Any city, state, country or Remote. Separate with commas.',
      maxLines: 3,
      minLines: 1,
    ),
    const SizedBox(height: s24),
    _buildChoice(
      label: 'Willing to relocate?',
      value: _willingToRelocate,
      items: const ['Yes', 'No', 'Remote Only', 'Hybrid Only'],
      onChanged: (v) => setState(() => _willingToRelocate = v),
    ),
  ];

  List<Widget> _educationFields() => [
    _ResponsiveFields(
      children: [
        Expanded(
          child: _buildTextField(
            controller: _degreeCtrl,
            label: 'Degree',
            hint: 'B.Tech, B.E., BCA or M.S.',
          ),
        ),
        const SizedBox(width: s16),
        Expanded(
          child: _buildTextField(
            controller: _branchCtrl,
            label: 'Branch or major',
            hint: 'Computer Science',
          ),
        ),
      ],
    ),
    _gap,
    _buildTextField(
      controller: _universityCtrl,
      label: 'College or university',
      hint: 'e.g. Pune University',
    ),
    _gap,
    _ResponsiveFields(
      children: [
        Expanded(
          child: _buildTextField(
            controller: _gradYearCtrl,
            label: 'Graduation year',
            hint: '2024',
            keyboardType: TextInputType.number,
          ),
        ),
        const SizedBox(width: s16),
        Expanded(
          child: _buildTextField(
            controller: _gpaCtrl,
            label: 'GPA or percentage',
            hint: '8.2 or 78%',
          ),
        ),
      ],
    ),
    _heading('Right to work'),
    _buildChoice(
      label: 'Authorized to work in the country you live in?',
      value: _workAuth,
      items: const ['Yes', 'No'],
      onChanged: (v) => setState(() => _workAuth = v),
    ),
    _gap,
    _buildChoice(
      label: 'Requires sponsorship?',
      value: _sponsorship,
      items: const ['No', 'Yes'],
      onChanged: (v) => setState(() => _sponsorship = v),
    ),
    _heading('Optional equal-opportunity answers'),
    _buildChoice(
      label: 'Gender',
      value: _gender,
      items: const ['Prefer not to say', 'Male', 'Female', 'Non-binary'],
      onChanged: (v) => setState(() => _gender = v),
    ),
    _gap,
    _buildChoice(
      label: 'Disability status',
      value: _disability,
      items: const ['Prefer not to say', 'No', 'Yes'],
      onChanged: (v) => setState(() => _disability = v),
    ),
  ];

  List<Widget> _linkFields() => [
    _buildTextField(
      controller: _linkedinCtrl,
      label: 'LinkedIn profile URL',
      hint: 'https://linkedin.com/in/username',
      keyboardType: TextInputType.url,
    ),
    _gap,
    _buildTextField(
      controller: _githubCtrl,
      label: 'GitHub profile URL',
      hint: 'https://github.com/username',
      keyboardType: TextInputType.url,
    ),
    _gap,
    _buildTextField(
      controller: _portfolioCtrl,
      label: 'Portfolio or personal website',
      hint: 'https://yourwebsite.com',
      keyboardType: TextInputType.url,
    ),
    _gap,
    _buildTextField(
      controller: _coverNoteCtrl,
      label: 'Default cover note',
      hint:
          'Hello! I am excited to apply for this role. My resume is attached.',
      helperText: 'Used when a form asks for a note to the recruiter.',
      maxLines: 8,
      minLines: 3,
    ),
  ];

  List<Widget> _yamlFields() => [
    Text(
      'This is the file on your server. A mistake here can stop the agent from reading your profile.',
      style: nrType(context, NrType.text),
    ),
    _gap,
    TextField(
      controller: _yamlCtrl,
      maxLines: 18,
      minLines: 8,
      style: nrType(context, NrType.small).copyWith(fontFamily: 'monospace'),
      decoration: const InputDecoration(hintText: '# Profile file contents'),
    ),
    _gap,
    NrButton(label: 'Save raw file', busy: _saving, onPressed: _saveRawYaml),
    const SizedBox(height: s8),
    NrButton(
      label: 'Save form changes and reload this file',
      kind: NrButtonKind.plain,
      onPressed: _saving ? null : _saveForm,
    ),
  ];

  Widget _heading(String text) => Padding(
    padding: const EdgeInsets.only(top: s24, bottom: s16),
    child: NrSectionTitle(text),
  );

  Widget _quiet(String text) => Text(
    text,
    style: nrType(
      context,
      NrType.small,
      color: AppTheme.textSecondaryOf(context),
    ),
  );

  static String? _yearly(String text) {
    final words = _payInWords(text);
    return words == null ? null : '$words a year';
  }

  /// "INR 24 lakh" for 2400000; null when it is not a whole amount.
  static String? _payInWords(String text) {
    final n = int.tryParse(
      text.trim().replaceAll(',', '').replaceAll('₹', '').trim(),
    );
    if (n == null || n <= 0) return null;
    String short(double v) =>
        v.toStringAsFixed(2).replaceFirst(RegExp(r'\.?0+$'), '');
    if (n >= 10000000) return 'INR ${short(n / 10000000)} crore';
    if (n >= 100000) return 'INR ${short(n / 100000)} lakh';
    return 'INR $n';
  }

  Future<void> _loadAdditions() async {
    if (_loadingAdditions) return;
    setState(() => _loadingAdditions = true);
    try {
      final res = await requireClientFrom(ref).masterPromptAdditions();
      if (!mounted) return;
      final raw = res['additions'];
      setState(() {
        _learnedAdditions = raw is List
            ? raw.whereType<Map>().map(_safeMap).toList()
            : const [];
      });
    } catch (_) {
      // Optional read-only display must never break profile loading.
    } finally {
      if (mounted) setState(() => _loadingAdditions = false);
    }
  }

  Future<void> _generateMasterPrompt() async {
    if (_generatingMaster || _saving) return;
    setState(() {
      _generatingMaster = true;
      _msg = null;
      _isError = false;
    });
    try {
      final res = await requireClientFrom(ref).generateMasterPrompt(
        brief: _briefNoteCtrl.text.trim(),
        existingPrompt: _masterPromptCtrl.text.trim(),
      );
      if (!mounted) return;
      final draft = '${res['master_prompt'] ?? ''}'.trim();
      final missing = res['missing_items'] is List
          ? (res['missing_items'] as List)
                .map((e) => '$e'.trim())
                .where((e) => e.isNotEmpty)
                .toList()
          : <String>[];
      setState(() {
        if (draft.isNotEmpty) _masterPromptCtrl.text = draft;
        _previewResult = null;
        _missingMasterItems = missing;
      });
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Draft ready. Review it, then save your profile to keep it.',
          ),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _msg = 'The draft could not be written: $e';
        _isError = true;
      });
    } finally {
      if (mounted) setState(() => _generatingMaster = false);
    }
  }

  Future<void> _previewMasterPrompt() async {
    final q = _previewQuestionCtrl.text.trim();
    if (q.isEmpty || _previewingQa) return;
    final draft = _masterPromptCtrl.text.trim();
    setState(() {
      _previewingQa = true;
      _previewResult = null;
    });
    try {
      final res = await requireClientFrom(ref).previewMasterPromptQa(
        question: q,
        kind: 'textarea',
        masterPrompt: draft,
      );
      if (!mounted || draft != _masterPromptCtrl.text.trim()) return;
      setState(() => _previewResult = _safeMap(res['result']));
    } catch (e) {
      if (!mounted || draft != _masterPromptCtrl.text.trim()) return;
      setState(
        () => _previewResult = {'status': 'needs_user', 'missing_reason': '$e'},
      );
    } finally {
      if (mounted) setState(() => _previewingQa = false);
    }
  }

  List<Widget> _masterFields() {
    final preview = _previewResult;
    final answered = preview?['status'] == 'answered';
    final empty = _masterPromptCtrl.text.trim().isEmpty;
    final quote = '${preview?['source_quote'] ?? ''}';
    return [
      Text(
        'The agent answers forms and writes emails from this text. '
        'Put one fact on each line, such as “AWS: 1 year” or “Notice period: 30 days”.',
        style: nrType(context, NrType.text),
      ),
      _gap,
      _buildTextField(
        controller: _masterPromptCtrl,
        label: 'Master profile',
        hint: 'Write or paste your facts here, or let the agent draft it from your resume below.',
        helperText:
            '${_grouped(_masterPromptCtrl.text.trim().length)} of 24,000 characters. '
            'Never put passwords or codes here.',
        minLines: 8,
        maxLines: 16,
        onChanged: (_) => setState(() {
          _previewResult = null;
          _missingMasterItems = const [];
        }),
      ),
      if (_missingMasterItems.isNotEmpty) ...[
        const SizedBox(height: s16),
        _panel(
          NrTone.needsYou,
          title: 'Worth adding',
          lines: _missingMasterItems,
        ),
      ],
      _heading(empty ? 'Draft it for me' : 'Add facts from my resume'),
      Text(
        empty
            ? 'The agent reads your resume and saved answers and writes a first draft. Nothing is kept until you save.'
            : 'The agent merges your resume and saved answers into the text above. Nothing is kept until you save.',
        style: nrType(
          context,
          NrType.small,
          color: AppTheme.textSecondaryOf(context),
        ),
      ),
      _gap,
      _buildTextField(
        controller: _briefNoteCtrl,
        label: 'Anything to include? (optional)',
        hint:
            'e.g. 3 years AWS and Terraform, notice 30 days, fine with hybrid',
        minLines: 1,
        maxLines: 3,
      ),
      const SizedBox(height: s16),
      NrButton(
        key: const ValueKey('generate-master-prompt'),
        label: _generatingMaster
            ? 'Writing your draft'
            : empty
            ? 'Generate from resume'
            : 'Merge from resume',
        icon: 'sparkles',
        kind: NrButtonKind.tonal,
        busy: _generatingMaster,
        onPressed: _saving ? null : _generateMasterPrompt,
      ),
      _heading('Try a question'),
      Text(
        'See what the agent would answer from the text above, before you save it.',
        style: nrType(
          context,
          NrType.small,
          color: AppTheme.textSecondaryOf(context),
        ),
      ),
      _gap,
      NrLabelled(
        'Test a question',
        child: TextField(
          controller: _previewQuestionCtrl,
          minLines: 1,
          maxLines: 5,
          onChanged: (_) => setState(() => _previewResult = null),
          enabled: !_previewingQa,
          style: nrType(context, NrType.text),
          decoration: const InputDecoration(
            hintText: 'e.g. How many years of AWS?',
          ),
        ),
      ),
      const SizedBox(height: s16),
      NrButton(
        key: const ValueKey('preview-master-prompt'),
        label: _previewingQa ? 'Thinking' : 'Show the answer',
        kind: NrButtonKind.tonal,
        busy: _previewingQa,
        onPressed: _previewQuestionCtrl.text.trim().isEmpty
            ? null
            : _previewMasterPrompt,
      ),
      if (preview != null) ...[
        const SizedBox(height: s16),
        _panel(
          key: const ValueKey('master-preview-result'),
          answered ? NrTone.info : NrTone.needsYou,
          title: answered ? 'Answer' : 'It would ask you',
          lines: [
            answered
                ? '${preview['answer'] ?? ''}'
                : '${preview['missing_reason'] ?? 'Your master profile does not say.'}',
          ],
          note: quote.isEmpty ? null : 'Based on $quote',
        ),
      ],
      const SizedBox(height: nrBlockGap),
      NrGroup(
        children: [
          NrDisclosure(
            title: 'Learned from your answers',
            subtitle: _loadingAdditions
                ? 'Loading'
                : _learnedAdditions.isEmpty
                ? 'Answers that work for every company are used too. None yet.'
                : '${_learnedAdditions.length} answers that work for every company are used too',
            icon: 'brain',
            children: [
              if (_learnedAdditions.isEmpty)
                Padding(
                  padding: const EdgeInsets.fromLTRB(s16, 0, s16, s16),
                  child: _quiet(
                    'Answer questions for all companies and they appear here.',
                  ),
                ),
              for (final item in _learnedAdditions.take(15))
                NrListRow(
                  title: '${item['question'] ?? ''}',
                  subtitle: _readableAnswer('${item['answer'] ?? ''}'),
                ),
              if (_learnedAdditions.length > 15)
                Padding(
                  padding: const EdgeInsets.fromLTRB(s16, 0, s16, s8),
                  child: TextButton(
                    onPressed: () => _open(_Page.answers),
                    child: const Text('See all saved answers'),
                  ),
                ),
            ],
          ),
        ],
      ),
    ];
  }

  static String _grouped(int n) =>
      '$n'.replaceAllMapped(RegExp(r'\B(?=(\d{3})+$)'), (_) => ',');

  Widget _panel(
    NrTone tone, {
    Key? key,
    required String title,
    required List<String> lines,
    String? note,
  }) {
    final (fill, ink) = nrToneColors(context, tone);
    return Semantics(
      key: key,
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.all(s16),
        decoration: BoxDecoration(
          color: fill,
          borderRadius: BorderRadius.circular(AppTheme.radiusObject),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              title,
              style: nrType(context, NrType.small, strong: true, color: ink),
            ),
            for (final line in lines) ...[
              const SizedBox(height: s4),
              Text(line, style: nrType(context, NrType.text)),
            ],
            if (note != null) ...[
              const SizedBox(height: s8),
              Text(note, style: nrType(context, NrType.small)),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildTextField({
    required TextEditingController controller,
    required String label,
    String? hint,
    String? helperText,
    TextInputType? keyboardType,
    int maxLines = 1,
    int? minLines,
    bool pickDate = false,
    ValueChanged<String>? onChanged,
  }) {
    void changed(String value) {
      if (_fieldErrors.containsKey(controller)) {
        setState(() => _fieldErrors.remove(controller));
      }
      onChanged?.call(value);
    }

    final enabled = !_saving && !_syncingResume;
    return NrLabelled(
      label,
      child: TextField(
        controller: controller,
        focusNode: _focusFor(controller),
        enabled: enabled,
        onChanged: changed,
        keyboardType:
            keyboardType ?? (maxLines > 1 ? TextInputType.multiline : null),
        minLines: minLines,
        maxLines: maxLines,
        style: nrType(context, NrType.text),
        decoration: InputDecoration(
          errorText: _fieldErrors[controller],
          errorMaxLines: 3,
          hintText: hint,
          hintMaxLines: maxLines > 1 ? 3 : 1,
          helperText: helperText,
          helperMaxLines: 3,
          suffixIcon: !pickDate
              ? null
              : IconButton(
                  tooltip: 'Pick a date',
                  onPressed: enabled
                      ? () async {
                          final today = DateTime.now();
                          final picked = await showDatePicker(
                            context: context,
                            initialDate:
                                DateTime.tryParse(controller.text.trim()) ??
                                today,
                            firstDate: DateTime(today.year - 10),
                            lastDate: DateTime(today.year + 10),
                          );
                          if (picked == null || !mounted) return;
                          controller.text = picked.toIso8601String().substring(
                            0,
                            10,
                          );
                          changed(controller.text);
                        }
                      : null,
                  icon: const LucideIcon('calendar', size: s24),
                ),
        ),
      ),
    );
  }

  static String _fmtExpValue(dynamic raw) {
    final n = raw is num ? raw : num.tryParse('${raw ?? ''}');
    if (n == null || !n.isFinite) return '';
    final r = double.parse(n.toStringAsFixed(1));
    return r == r.roundToDouble() ? '${r.toInt()}' : '$r';
  }

  static num? _parseExpNumber(String text) {
    final n = num.tryParse(text.trim());
    if (n == null || !n.isFinite) return null;
    final r = double.parse(n.toStringAsFixed(1));
    return r == r.roundToDouble() ? r.toInt() : r;
  }

  List<Widget> _buildResumeExperienceHint(BuildContext context) {
    final exp = _resumeExperience;
    if (exp == null) return const [];
    final est = _fmtExpValue(exp['estimated_years']);
    if (est.isEmpty) return const [];
    final internships = _safeList(exp['internships']);
    final internNames = internships
        .map((e) => '${_safeMap(e)['name'] ?? ''}'.trim())
        .where((s) => s.isNotEmpty)
        .toSet()
        .toList();
    final internYrs = _fmtExpValue(exp['internship_years']);
    final internNote = internNames.isNotEmpty
        ? ' (${internYrs.isNotEmpty ? '$internYrs yrs ' : ''}internship: ${internNames.join(', ')})'
        : '';
    // As far in as the help text of a field.
    const under = EdgeInsetsDirectional.only(start: s16);
    if (_prefilledExpFromResume && _experienceYearsCtrl.text.trim() == est) {
      return [
        const SizedBox(height: s8),
        Padding(
          padding: under,
          child: _quiet(
            'Pre-filled from your resume$internNote. Not saved until you tap Save profile.',
          ),
        ),
      ];
    }
    return [
      Padding(
        padding: under,
        child: Wrap(
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 8,
          children: [
            _quiet(resumeExperienceLabel(est, internNote)),
            // Nothing to take over when the field already says the same.
            if (_experienceYearsCtrl.text.trim() != est)
              TextButton(
                style: TextButton.styleFrom(padding: EdgeInsets.zero),
                onPressed: (_saving || _syncingResume)
                    ? null
                    : () => setState(() {
                        _experienceYearsCtrl.text = est;
                        _prefilledExpFromResume = false;
                      }),
                child: const Text('Use this'),
              ),
          ],
        ),
      ),
    ];
  }

  Widget _buildJobYearsSection(BuildContext context) {
    final isRange = _jobYearsMode == 'range';
    final curYears = num.tryParse(_experienceYearsCtrl.text.trim());
    final autoMax = (curYears != null && curYears.isFinite && curYears >= 0)
        ? _fmtExpValue(curYears + 2)
        : '';
    final locked = _saving || _syncingResume;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Experience of jobs you want',
          style: nrType(context, NrType.text, strong: true),
        ),
        const SizedBox(height: s8),
        NrChoiceGrid<String>(
          choices: const [
            NrChoice('auto', 'Auto (from your years)'),
            NrChoice('range', 'Pick a range'),
          ],
          selected: {_jobYearsMode},
          onSelected: locked
              ? null
              : (mode) => setState(() {
                  _jobYearsMode = mode;
                  if (mode == 'auto') {
                    _fieldErrors.remove(_minJobYearsCtrl);
                    _fieldErrors.remove(_maxJobYearsCtrl);
                    return;
                  }
                  if (_minJobYearsCtrl.text.trim().isEmpty &&
                      _maxJobYearsCtrl.text.trim().isEmpty) {
                    _minJobYearsCtrl.text = '0';
                    final years =
                        curYears != null && curYears.isFinite && curYears >= 0
                        ? curYears
                        : 0;
                    _maxJobYearsCtrl.text = _fmtExpValue(
                      (years + 2).clamp(0, 30),
                    );
                  }
                }),
        ),
        const SizedBox(height: s8),
        if (!isRange)
          _quiet(
            _jobYearsMode == 'legacy'
                ? 'Using your current limit. Pick one to change it.'
                : autoMax.isNotEmpty
                ? 'Shows jobs up to $autoMax years (your years + 2).'
                : 'Shows jobs up to your years + 2.',
          )
        else ...[
          _quiet('Leave one limit blank for an open-ended range.'),
          const SizedBox(height: s16),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: _buildTextField(
                  controller: _minJobYearsCtrl,
                  label: 'Min years',
                  hint: '0',
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                  ),
                ),
              ),
              const SizedBox(width: s16),
              Expanded(
                child: _buildTextField(
                  controller: _maxJobYearsCtrl,
                  label: 'Max years',
                  hint: '30',
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                  ),
                ),
              ),
            ],
          ),
        ],
      ],
    );
  }

  String _canonicalSkill(String skill) {
    final value = skill.trim().toLowerCase().replaceAll(RegExp(r'\s+'), ' ');
    return const {
          'k8s': 'kubernetes',
          'js': 'javascript',
          'ts': 'typescript',
          'nodejs': 'node.js',
          'node js': 'node.js',
          'postgres': 'postgresql',
          'py': 'python',
        }[value] ??
        value;
  }

  List<Widget> _screeningFields() {
    const labels = <String, (String, String?)>{
      'nationality': ('Nationality', null),
      'earliest_start_date': ('Earliest start date', 'YYYY-MM-DD'),
      'willing_to_travel_percent': ('Willing to travel (%)', '0 to 100'),
      'how_did_you_hear': ('How did you hear about the job?', null),
      'languages': ('Languages', 'English, Hindi'),
      'reason_for_change': ('Reason for change', null),
    };
    return [
      Text(
        'Forms ask these again and again. Leave anything you are unsure of blank and the agent will ask you instead.',
        style: nrType(context, NrType.text),
      ),
      const SizedBox(height: s24),
      _buildChoice(
        label: 'Preferred work mode',
        helperText: "Any lets the agent pick the job's own work mode.",
        value: _screeningChoices['work_mode'] ?? '',
        items: const ['remote', 'hybrid', 'onsite', 'any'],
        onChanged: (v) => setState(() => _screeningChoices['work_mode'] = v),
      ),
      for (final entry in _screeningBooleans.entries) ...[
        _gap,
        _buildChoice(
          label: entry.value,
          helperText: entry.key == 'previously_employed_here'
              ? 'The bot checks past employers for each company using your work history. This answer is used only when your work history is empty.'
              : null,
          value: _screeningChoices[entry.key] ?? '',
          items: const ['Yes', 'No'],
          onChanged: (v) => setState(() => _screeningChoices[entry.key] = v),
        ),
      ],
      _heading('In your words'),
      for (final entry in labels.entries) ...[
        if (entry.key != labels.keys.first) _gap,
        _buildTextField(
          controller: _screeningText[entry.key]!,
          label: entry.value.$1,
          hint: entry.value.$2,
          helperText: entry.key == 'languages' ? 'Separate with commas.' : null,
          pickDate: entry.key == 'earliest_start_date',
          keyboardType: entry.key == 'willing_to_travel_percent'
              ? const TextInputType.numberWithOptions(decimal: true)
              : TextInputType.text,
        ),
      ],
      _heading('Years with each skill'),
      for (final row in _skillRows) ...[
        Row(
          key: ObjectKey(row.$1),
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              flex: 3,
              child: _buildTextField(controller: row.$1, label: 'Skill'),
            ),
            const SizedBox(width: s8),
            Expanded(
              flex: 2,
              child: _buildTextField(
                controller: row.$2,
                label: 'Years',
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
              ),
            ),
            IconButton(
              tooltip: 'Remove skill',
              onPressed: _saving
                  ? null
                  : () => setState(() {
                      _skillRows.remove(row);
                      _retiredSkillRows.add(row);
                    }),
              icon: LucideIcon(
                'x',
                size: s24,
                color: AppTheme.textSecondaryOf(context),
              ),
            ),
          ],
        ),
        const SizedBox(height: s16),
      ],
      NrButton(
        key: const ValueKey('add-screening-skill'),
        label: 'Add skill',
        icon: 'plus',
        kind: NrButtonKind.tonal,
        onPressed: _saving
            ? null
            : () => setState(
                () => _skillRows.add((
                  TextEditingController(),
                  TextEditingController(),
                )),
              ),
      ),
    ];
  }

  /// One question with its answers: Yes and No at its right, others below it.
  /// With large text all stand below. An unanswered one stays unknown,
  /// and a set one can be cleared again.
  Widget _buildChoice({
    required String label,
    String? helperText,
    required String value,
    required List<String> items,
    required ValueChanged<String> onChanged,
  }) {
    final enabled = !_saving && !_syncingResume;
    final saved = items.where((i) => i.toLowerCase() == value.toLowerCase());
    String shown(String v) => switch (v) {
      'onsite' => 'On-site',
      _ when v.isEmpty => v,
      _ => v[0].toUpperCase() + v.substring(1).replaceAll(' Only', ' only'),
    };
    final words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(label, style: nrType(context, NrType.text, strong: true)),
        if (helperText != null) _quiet(helperText),
      ],
    );
    final grid = NrChoiceGrid<String>(
      choices: [
        for (final item in [
          ...items,
          if (value.isNotEmpty && saved.isEmpty) value,
        ])
          NrChoice(item, shown(item)),
      ],
      selected: {if (value.isNotEmpty) saved.isEmpty ? value : saved.first},
      columns: items.length == 2 && saved.length == (value.isEmpty ? 0 : 1)
          ? 2
          : null,
      onSelected: enabled ? onChanged : null,
    );
    final clear = value.isEmpty
        ? null
        : Transform.translate(
            offset: const Offset(-s8, 0),
            child: TextButton(
              style: TextButton.styleFrom(
                padding: const EdgeInsets.symmetric(horizontal: s8),
              ),
              onPressed: enabled ? () => onChanged('') : null,
              child: Text('Clear', semanticsLabel: 'Clear $label'),
            ),
          );
    return Semantics(
      key: ValueKey('choice:$label'),
      container: true,
      explicitChildNodes: true,
      child: LayoutBuilder(
        builder: (context, box) {
          final beside =
              items.length == 2 &&
              (value.isEmpty || saved.isNotEmpty) &&
              !nrLargeText(context) &&
              box.maxWidth >= 320;
          if (beside) {
            return Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [words, ?clear],
                  ),
                ),
                const SizedBox(width: s16),
                SizedBox(width: 184, child: grid),
              ],
            );
          }
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              words,
              const SizedBox(height: s8),
              grid,
              ?clear,
            ],
          );
        },
      ),
    );
  }

  Future<void> _changeQa(Future<bool> Function() change, String failure) async {
    if (!mounted || _qaBusy) return;
    setState(() => _qaBusy = true);
    try {
      if (!await change()) throw StateError(failure);
      if (mounted) {
        // The counts on More and Home come from these.
        ref.invalidate(memoryVaultProvider);
        ref.invalidate(pendingQuestionsProvider);
        await _loadQa();
      }
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(error is StateError ? error.message : '$error'),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _qaBusy = false);
    }
  }

  Future<void> _editQa(Map<String, dynamic> q, {String? choice}) async {
    final id = q['id'] as int;
    final edited = await showNrSheet<({String answer, String? country})>(
      context,
      builder: (_) =>
          _AnswerSheet(question: q, scope: _scopeLine(q), choice: choice),
    );
    if (edited == null || !mounted) return;
    await _changeQa(
      () =>
          requireClientFrom(ref)
              .answerFormQuestion(id, edited.answer, country: edited.country),
      'The answer was not saved.',
    );
  }

  Future<void> _deleteQa(int id, String question) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        scrollable: true,
        title: const Text('Delete saved question?'),
        content: Text('Remove the saved answer to "$question"?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    await _changeQa(
      () => requireClientFrom(ref).deleteFormQuestion(id),
      'The question was not deleted.',
    );
  }

  // ---------------------------------------------------------------------
  // Saved form answers

  static const _everyCompany = 'All companies';

  List<Map<String, dynamic>> get _questions =>
      _qaList.whereType<Map>().map(_safeMap).toList();

  static bool _answeredQ(Map<String, dynamic> q) =>
      '${q['answer'] ?? ''}'.trim().isNotEmpty;

  List<Map<String, dynamic>> get _waitingQuestions =>
      _questions.where((q) => !_answeredQ(q)).toList();

  static String _companyOf(Map<String, dynamic> q) {
    final company = '${q['company'] ?? ''}'.trim();
    final scope = '${q['scope'] ?? company}'.trim();
    return scope.isEmpty
        ? _everyCompany
        : scope == '__unknown_company__'
        ? 'Company unknown'
        : company.isNotEmpty
        ? company
        : scope;
  }

  static String _scopeLine(Map<String, dynamic> q) {
    final company = _companyOf(q);
    final job = '${q['source_job_title'] ?? ''}'.trim();
    return company == _everyCompany
        ? 'Used for all companies'
        : job.isEmpty
        ? 'Only for $company'
        : 'Only for $company, $job';
  }

  static String _asked(Map<String, dynamic> q) {
    final seen = (q['seen'] as num? ?? 0).toInt();
    return seen <= 0
        ? ''
        : seen == 1
        ? 'Asked once'
        : 'Asked $seen times';
  }

  List<Widget> _answersPage() {
    final all = _questions;
    final waitingAll = _waitingQuestions.length;
    final query = _qaQuery.trim().toLowerCase();
    final found = query.isEmpty
        ? all
        : all
              .where(
                (q) =>
                    '${q['question'] ?? ''} ${q['context'] ?? ''} ${q['company'] ?? ''} ${q['answer'] ?? ''}'
                        .toLowerCase()
                        .contains(query),
              )
              .toList();
    final waiting = _qaFilter == 'answered'
        ? const <Map<String, dynamic>>[]
        : found.where((q) => !_answeredQ(q)).toList();
    final groups = <String, List<Map<String, dynamic>>>{};
    if (_qaFilter != 'unresolved') {
      for (final q in found.where(_answeredQ)) {
        groups.putIfAbsent(_companyOf(q), () => []).add(q);
      }
    }
    // Answers for every company first: they are the ones worth keeping right.
    final companies = groups.keys.toList()
      ..sort(
        (a, b) => a == b
            ? 0
            : a == _everyCompany
            ? -1
            : b == _everyCompany
            ? 1
            : a.toLowerCase().compareTo(b.toLowerCase()),
      );
    if (_loadingQa && all.isEmpty) {
      return const [NrSkeletonList(leading: false, padding: EdgeInsets.zero)];
    }
    if (_qaFailed && all.isEmpty) {
      return [ErrorPanel(error: _qaError ?? '', onRetry: _loadQa)];
    }
    if (all.isEmpty) {
      return [
        NrEmpty(
          kind: NrIllustrationKind.done,
          title: 'No saved answers yet',
          message: 'When a form asks something new, it appears here. Answer once and the agent reuses it.',
          actionLabel: 'Add an answer',
          onAction: _showAddCustomQaModal,
        ),
      ];
    }
    return [
      NrSearchField(
        fieldKey: const ValueKey('qa-search-field'),
        controller: _qaSearchCtrl,
        hint: 'Search questions or companies',
        onChanged: (v) => setState(() => _qaQuery = v),
      ),
      const SizedBox(height: s8),
      NrChipBar<String>(
        padding: EdgeInsets.zero,
        selected: _qaFilter,
        onSelected: (v) => setState(() => _qaFilter = v),
        items: [
          NrChipItem(
            'all',
            'All',
            count: all.length,
            key: const ValueKey('qa-filter-all'),
          ),
          NrChipItem(
            'unresolved',
            'Waiting',
            count: waitingAll,
            needsYou: true,
            key: const ValueKey('qa-filter-unresolved'),
          ),
          NrChipItem(
            'answered',
            'Answered',
            count: all.length - waitingAll,
            key: const ValueKey('qa-filter-answered'),
          ),
        ],
      ),
      if (waiting.isEmpty && groups.isEmpty)
        NrEmpty(
          kind: query.isEmpty
              ? NrIllustrationKind.done
              : NrIllustrationKind.search,
          title: query.isEmpty ? 'Nothing here' : 'No question matches that',
          message: query.isEmpty && _qaFilter == 'unresolved'
              ? 'Every question has an answer.'
              : 'Try another word or choose All.',
        ),
      if (waiting.isNotEmpty)
        NrSection(
          title: 'Waiting for you',
          child: NrGroup(children: [for (final q in waiting) _waitingRow(q)]),
        ),
      if (companies.isNotEmpty)
        NrSection(
          title: 'Answered',
          child: NrGroup(
            dividerIndent: _rowIndent,
            children: [
              for (final company in companies)
                ..._companyRows(
                  company,
                  groups[company]!,
                  forceOpen: query.isNotEmpty,
                ),
            ],
          ),
        ),
    ];
  }

  Widget _waitingRow(Map<String, dynamic> q) {
    final options = _optionsOf(q);
    final asked = _asked(q);
    // A short single choice is offered right here; the sheet only confirms it.
    final quick =
        options.isNotEmpty &&
        options.length <= 4 &&
        !_isListQuestion(q) &&
        options.every((o) => o.length <= 24);
    return Padding(
      key: ValueKey('saved-question-${q['id']}'),
      padding: const EdgeInsets.all(s16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      questionLabel(q),
                      style: nrType(context, NrType.text, strong: true),
                    ),
                    const SizedBox(height: s4),
                    _quiet(
                      [
                        _scopeLine(q),
                        if (asked.isNotEmpty) asked.toLowerCase(),
                      ].join(', '),
                    ),
                  ],
                ),
              ),
              Transform.translate(
                offset: const Offset(s8, -s8),
                child: _qaButton(
                  'trash-2',
                  'Delete',
                  () => _deleteQa(q['id'] as int, questionLabel(q)),
                ),
              ),
            ],
          ),
          const SizedBox(height: s8),
          if (quick)
            NrChoiceGrid<String>(
              choices: [for (final option in options) NrChoice(option, option)],
              selected: const {},
              onSelected: _qaBusy
                  ? null
                  : (option) => _editQa(q, choice: option),
            )
          else
            Align(
              alignment: Alignment.centerLeft,
              child: Transform.translate(
                offset: const Offset(-s8, 0),
                child: NrButton(
                  label: 'Answer',
                  kind: NrButtonKind.needsYouPlain,
                  expand: false,
                  onPressed: _qaBusy ? null : () => _editQa(q),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _qaButton(String icon, String tooltip, VoidCallback run) => IconButton(
    tooltip: tooltip,
    onPressed: _qaBusy ? null : run,
    icon: LucideIcon(icon, size: s24, color: AppTheme.textSecondaryOf(context)),
  );

  List<Widget> _companyRows(
    String company,
    List<Map<String, dynamic>> rows, {
    required bool forceOpen,
  }) {
    final open = forceOpen || _openCompanies.contains(company);
    return [
      Semantics(
        key: ValueKey('qa-group-$company'),
        button: true,
        expanded: open,
        child: NrListRow(
          leading: company == _everyCompany
              ? const NrIconTile('globe', tint: NrTint.profile)
              : NrMonogram(company),
          title: company,
          subtitle: '${rows.length} ${rows.length == 1 ? 'answer' : 'answers'}',
          trailing: AnimatedRotation(
            turns: open ? .5 : 0,
            duration: nrMotion(context),
            child: LucideIcon(
              'chevron-down',
              size: s16,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
          onTap: () => setState(
            () => open
                ? _openCompanies.remove(company)
                : _openCompanies.add(company),
          ),
        ),
      ),
      if (open)
        for (final q in rows) _savedRow(q),
    ];
  }

  Widget _savedRow(Map<String, dynamic> q) {
    final question = questionLabel(q);
    final asked = _asked(q);
    return InkWell(
      key: ValueKey('saved-question-${q['id']}'),
      onTap: _qaBusy ? null : () => _editQa(q),
      child: Padding(
        padding: EdgeInsets.fromLTRB(_rowIndent, s8, s8, s8),
        child: Row(
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _quiet(question),
                  Text(
                    _readableAnswer('${q['answer'] ?? ''}'),
                    style: nrType(context, NrType.text, strong: true),
                  ),
                  if (asked.isNotEmpty) _quiet(asked),
                ],
              ),
            ),
            _qaButton('pencil', 'Edit', () => _editQa(q)),
            _qaButton(
              'trash-2',
              'Delete',
              () => _deleteQa(q['id'] as int, question),
            ),
          ],
        ),
      ),
    );
  }
}

List<String> _optionsOf(Map<String, dynamic> q) =>
    (q['options'] as List? ?? const [])
        .map((o) => '$o'.trim())
        .where((o) => o.isNotEmpty)
        .toList();

/// Items of an answer saved as a list, or null for a plain answer.
List<String>? _listAnswer(String answer) {
  if (!answer.trimLeft().startsWith('[')) return null;
  try {
    if (jsonDecode(answer) is! List) return null;
  } on FormatException {
    return null;
  }
  return parseMultiItems(answer);
}

String _readableAnswer(String answer) =>
    _listAnswer(answer)?.join(', ') ?? answer;

bool _isListQuestion(Map<String, dynamic> q) =>
    q['multi'] == true ||
    isChipListQuestion(q) ||
    _listAnswer('${q['answer'] ?? ''}') != null;

/// Plain name of a server profile field such as "compensation.notice_period_days".
String profileFieldName(String field) {
  final key = field.split(' ').first.split('.').last;
  return switch (key) {
    'current_ctc_inr' => 'current pay',
    'expected_ctc_inr' => 'expected pay',
    'notice_period_days' => 'notice period',
    'resume_path' => 'resume',
    'phone' => 'phone number',
    _ => key.replaceAll('_', ' '),
  };
}

/// Answer one saved or waiting question.
class _AnswerSheet extends StatefulWidget {
  const _AnswerSheet({
    required this.question,
    required this.scope,
    this.choice,
  });

  final Map<String, dynamic> question;
  final String scope;

  /// Option already tapped in the list.
  final String? choice;

  @override
  State<_AnswerSheet> createState() => _AnswerSheetState();
}

class _AnswerSheetState extends State<_AnswerSheet> {
  late final _options = _optionsOf(widget.question);
  late final _isList = _isListQuestion(widget.question);
  late final String _saved = '${widget.question['answer'] ?? ''}';
  late final _text = TextEditingController(
    text: _isList ? '' : widget.choice ?? _saved,
  );
  late List<String> _items = _isList && _saved.trim().isNotEmpty
      ? parseMultiItems(_saved)
      : const [];
  final _country = TextEditingController();
  String? _error;
  String? _countryError;

  bool get _needsCountry => widget.question['requires_country'] == true;

  @override
  void dispose() {
    _text.dispose();
    _country.dispose();
    super.dispose();
  }

  void _save() {
    final answer = _isList
        ? encodeMultiItems(_items, pendingText: _text.text)
        : _text.text.trim();
    final country = _country.text.trim();
    setState(() {
      _error = answer.isEmpty ? 'Enter an answer' : null;
      _countryError = _needsCountry && country.isEmpty
          ? 'Enter a country'
          : null;
    });
    if (_error != null || _countryError != null) return;
    Navigator.pop(context, (
      answer: answer,
      country: _needsCountry ? country : null,
    ));
  }

  @override
  Widget build(BuildContext context) => NrSheet(
    title: questionLabel(widget.question),
    subtitle: widget.scope,
    footer: NrButton(label: 'Save answer', onPressed: _save),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (_isList && _options.isNotEmpty)
          MultiSelectChipGroup(
            options: {..._options, ..._items}.toList(),
            selected: _items,
            onChanged: (items) => setState(() => _items = items),
          )
        else if (_isList)
          MultiItemChipField(
            items: _items,
            controller: _text,
            onChanged: (items) => setState(() => _items = items),
          )
        else ...[
          if (_options.isNotEmpty) ...[
            ListenableBuilder(
              listenable: _text,
              builder: (context, _) => NrChoiceGrid<String>(
                choices: [
                  for (final option in _options) NrChoice(option, option),
                ],
                selected: {_text.text.trim()},
                onSelected: (option) => _text.text = option,
              ),
            ),
            const SizedBox(height: s16),
          ],
          NrLabelled(
            'Answer',
            child: TextField(
              controller: _text,
              autofocus: _options.isEmpty,
              minLines: 1,
              maxLines: 6,
              style: nrType(context, NrType.text),
              decoration: InputDecoration(errorText: _error),
            ),
          ),
        ],
        if (_isList && _error != null) ...[
          const SizedBox(height: s8),
          Text(
            _error!,
            style: nrType(
              context,
              NrType.small,
              color: AppTheme.errorOf(context),
            ),
          ),
        ],
        if (_needsCountry) ...[
          const SizedBox(height: s16),
          NrLabelled(
            'Country of employment',
            child: TextField(
              controller: _country,
              style: nrType(context, NrType.text),
              decoration: InputDecoration(
                helperText: 'The right answer depends on the country.',
                errorText: _countryError,
              ),
            ),
          ),
        ],
      ],
    ),
  );
}

/// Save an answer before any form asks for it.
class _AddCustomQaSheet extends StatefulWidget {
  const _AddCustomQaSheet({required this.onSave, required this.onError});

  final Future<void> Function(String question, String answer) onSave;
  final void Function(Object error) onError;

  @override
  State<_AddCustomQaSheet> createState() => _AddCustomQaSheetState();
}

class _AddCustomQaSheetState extends State<_AddCustomQaSheet> {
  final _qCtrl = TextEditingController();
  final _aCtrl = TextEditingController();
  String? _qError;
  String? _aError;

  @override
  void dispose() {
    _qCtrl.dispose();
    _aCtrl.dispose();
    super.dispose();
  }

  void _submit() {
    final question = _qCtrl.text.trim();
    final answer = _aCtrl.text.trim();
    if (question.isEmpty || answer.isEmpty) {
      setState(() {
        _qError = question.isEmpty ? 'Enter a question or field label.' : null;
        _aError = answer.isEmpty ? 'Enter your saved answer.' : null;
      });
      return;
    }
    final onSave = widget.onSave;
    final onError = widget.onError;
    Navigator.pop(context);
    onSave(question, answer).catchError(onError);
  }

  @override
  Widget build(BuildContext context) => NrSheet(
    title: 'Add an answer',
    subtitle: 'For facts any company may ask, such as your notice period. Answer one company’s own question from its waiting row.',
    footer: NrButton(label: 'Save answer', onPressed: _submit),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        NrLabelled(
          'Question',
          child: TextField(
            controller: _qCtrl,
            autofocus: true,
            textInputAction: TextInputAction.next,
            style: nrType(context, NrType.text),
            onChanged: (_) {
              if (_qError != null) setState(() => _qError = null);
            },
            decoration: InputDecoration(
              hintText: 'e.g. Notice period (days)',
              errorText: _qError,
            ),
          ),
        ),
        const SizedBox(height: s16),
        NrLabelled(
          'Your answer',
          child: TextField(
            controller: _aCtrl,
            minLines: 1,
            maxLines: 5,
            style: nrType(context, NrType.text),
            onChanged: (_) {
              if (_aError != null) setState(() => _aError = null);
            },
            decoration: InputDecoration(
              hintText: 'e.g. 30',
              errorText: _aError,
            ),
          ),
        ),
      ],
    ),
  );
}

class _ResponsiveFields extends StatelessWidget {
  const _ResponsiveFields({required this.children});
  final List<Widget> children;
  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      if (constraints.maxWidth >= 560 &&
          MediaQuery.textScalerOf(context).scale(14) <= 20) {
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: children,
        );
      }
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final child in children)
            if (child is Expanded)
              child.child
            else if (child is SizedBox)
              const SizedBox(height: s16)
            else
              child,
        ],
      );
    },
  );
}
