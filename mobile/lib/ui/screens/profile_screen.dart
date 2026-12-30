import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../state/providers.dart';
import '../../models/profile_patch.dart';
import '../widgets/common.dart';
import '../theme.dart';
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

/// Modern collapsible accordion Profile Editor supporting structured compensation,
/// experience, ATS facts, demographics, and screening Q&A.
/// Singular "1 year" for 1 / 1.0, plural otherwise.
@visibleForTesting
String resumeExperienceLabel(String est, String internNote) {
  final one = est == '1' || est == '1.0';
  return 'Your resume shows about ${one ? '1 year' : '$est years'}$internNote';
}

class ProfileEditorScreen extends ConsumerWidget {
  const ProfileEditorScreen({super.key, this.initialSection});

  final String? initialSection;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final client = ref.watch(clientProvider);
    if (client == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Profile')),
        body: const SingleChildScrollView(
          padding: EdgeInsets.all(16),
          child: NotConnectedCard(
            message: 'Connect your server to load and edit your profile.',
          ),
        ),
      );
    }
    return _ConnectedProfile(key: ObjectKey(client), initialSection: initialSection);
  }
}

class _ConnectedProfile extends ConsumerStatefulWidget {
  const _ConnectedProfile({super.key, this.initialSection});

  final String? initialSection;

  @override
  ConsumerState<_ConnectedProfile> createState() =>
      _ProfileEditorScreenState();
}

class _ProfileEditorScreenState extends ConsumerState<_ConnectedProfile> {
  final _savedAnswersKey = GlobalKey();
  bool _scrolledToInitialSection = false;
  bool _loading = true;
  bool _loadFailed = false;
  bool _saving = false;
  bool _reloadBeforeSave = false;
  bool _unresolvedSafetyWrite = false;
  final Set<String> _ambiguousSafetyKeys = {};
  bool _syncingResume = false;
  bool _liveConfirmed = false;
  // ON means safety.dry_run_default is false: the scheduled autopilot sends.
  bool _autopilotSends = false;
  bool _noApplyLimits = false;
  bool _loadedNoApplyLimits = false;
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
    super.dispose();
  }

  List<TextEditingController> get _formControllers => [
    ..._screeningText.values,
    _currentCtcCtrl,
    _expectedCtcCtrl,
    _minCtcCtrl,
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
    _liveConfirmed =
        _safeMap(_profile['safety'])['confirmed_by_user'] == true;
    _autopilotSends =
        _safeMap(_profile['safety'])['dry_run_default'] == false;
    // In the profile, null means no limit; a missing daily limit blocks live runs.
    final limits = _safeMap(_profile['limits']);
    final perRun = _safeMap(_safeMap(_profile['autopilot'])['apply_limits']);
    _noApplyLimits = _loadedNoApplyLimits =
        limits.containsKey('max_applies_per_day_total') &&
        limits['max_applies_per_day_total'] == null &&
        perRun['linkedin'] == null &&
        perRun['naukri'] == null;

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
    _skillsCtrl.text = _safeList(search['skills'])
        .map((e) => '$e')
        .join(', ');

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
      _msg = 'Error loading profile: $e';
      _isError = true;
      _loadFailed = true;
    } finally {
      if (mounted) {
        setState(() => _loading = false);
        if (!_loadFailed &&
            widget.initialSection == 'answers' &&
            !_scrolledToInitialSection) {
          _scrolledToInitialSection = true;
          WidgetsBinding.instance.addPostFrameCallback((_) {
            final ctx = _savedAnswersKey.currentContext;
            if (ctx != null) {
              Scrollable.ensureVisible(
                ctx,
                duration: const Duration(milliseconds: 250),
                curve: Curves.easeOut,
              );
            }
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
              const SizedBox(height: 16),
              JsonView({
                'applicant': suggestion['applicant'],
                'search': suggestion['search'],
              }),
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
        errors[_minJobYearsCtrl] = 'Min years cannot be greater than max years.';
      }
    }
    bounded(_noticeDaysCtrl, 'Notice period', 180);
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
      }
    });
    return errors.isEmpty;
  }

  Future<void> _loadQa() async {
    if (!mounted) return;
    setState(() => _loadingQa = true);
    try {
      final client = requireClientFrom(ref);
      final qList = await client.formQuestions(all: true);
      if (mounted) setState(() => _qaList = qList);
    } catch (error) {
      if (mounted) {
        setState(() {
          _isError = true;
          _msg = 'Screening questions could not be loaded: $error';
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
          title: const Text('Confirm your application profile'),
          content: const Text(
            'Enable this only after reviewing your resume, contact details, salary and notice period. '
            'Live emails, applications and existing live scheduled tasks can run using this profile when permitted by your settings. '
            'Dry runs will still send nothing.',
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
        // goes back to preview; re-enabling it later asks again.
        if (!enabled) _autopilotSends = false;
      });
    }
  }

  Future<void> _changeAutopilotSends(bool enabled) async {
    if (enabled) {
      final hours = _safeMap(_profile['autopilot'])['schedule_every_hours'];
      final cap = _safeMap(_profile['limits'])['max_applies_per_day_total'];
      final every = hours is num && hours > 0
          ? 'every ${hours == hours.roundToDouble() ? hours.toInt() : hours} hours'
          : 'on its schedule';
      final limit = _noApplyLimits
          ? 'with no daily limit'
          : cap is num
          ? 'up to your daily limit of ${cap.toInt()}'
          : 'up to your daily limit';
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Send real applications?'),
          content: Text(
            'Full Autopilot will send real applications $every, $limit. '
            'This changes your shared default, so scheduled emails and '
            'scheduled application alarms that use the default also become real. '
            'You can stop it any time with the Stop button on Home.',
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
      var reloaded = false;
      if (_reloadBeforeSave || _unresolvedSafetyWrite) {
        final draft = _captureFormDraft();
        final baseline = _initialFormDraft;
        final ambiguous = Set<String>.from(_ambiguousSafetyKeys);
        final fresh = await requireClientFrom(ref).profile();
        if (!mounted) return;
        _applyLoadedProfile(fresh);
        _reapplyDraftChanges(
          baseline,
          draft,
          ambiguousSafetyKeys: ambiguous,
        );
        _reloadBeforeSave = false;
        _unresolvedSafetyWrite = false;
        _ambiguousSafetyKeys.clear();
        reloaded = true;
      }
      final patch = changedProfileFields(
        _initialFormProfile,
        _buildProfileJson(),
      );
      if (_noApplyLimits != _loadedNoApplyLimits) {
        // Explicit nulls: comparing with a missing value would drop them.
        patch['limits'] = {
          ..._safeMap(patch['limits']),
          'max_applies_per_day_total': _noApplyLimits ? null : 100,
        };
        if (_noApplyLimits) {
          patch['autopilot'] = {
            ..._safeMap(patch['autopilot']),
            'apply_limits': {'linkedin': null, 'naukri': null},
            // LinkedIn jobs that lead to a company form count here too.
            'career_apply_max_per_day': null,
          };
        } else if (_safeMap(_profile['autopilot'])
                .containsKey('career_apply_max_per_day') &&
            _safeMap(_profile['autopilot'])['career_apply_max_per_day'] ==
                null) {
          patch['autopilot'] = {
            ..._safeMap(patch['autopilot']),
            'career_apply_max_per_day': 40,
          };
        }
      }
      if (_jobYearsMode == 'auto' && _initialJobYearsMode == 'legacy') {
        final sp = _safeMap(patch['search']);
        sp['min_job_years'] = null;
        sp['max_job_years'] = null;
        patch['search'] = sp;
      }
      if (patch.isEmpty) {
        if (reloaded) {
          ref.invalidate(statusProvider);
          ref.invalidate(profileProvider);
        }
        if (!mounted) return;
        setState(() {
          _isError = false;
          _msg = 'No profile changes to save.';
        });
        return;
      }
      final safetyPatch = patch['safety'];
      sentSafetyKeys = safetyPatch is Map
          ? safetyPatch.keys.map((k) => '$k').toSet()
          : <String>{};
      final response = await requireClientFrom(ref).patchProfile(patch);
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
            : 'Changes saved.$recheckNote Still needed: ${missing.join(', ')}';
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
      final res = await client.saveProfile(_yamlCtrl.text);
      if (!mounted) return;
      final miss = (res['missing_profile_fields'] as List?) ?? const [];
      setState(() {
        _isError = false;
        _msg = miss.isEmpty
            ? 'YAML Profile saved!'
            : 'Saved with missing fields: ${miss.join(', ')}';
      });
      ref.invalidate(statusProvider);
      await _load();
    } catch (e) {
      _reloadBeforeSave = true;
      _unresolvedSafetyWrite = true;
      if (!mounted) return;
      setState(() {
        _isError = true;
        _msg = 'YAML error: $e';
      });
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  void _showAddCustomQaModal() {
    showModalBottomSheet<void>(
      context: context,
      useRootNavigator: true,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: AppTheme.surfaceOf(context),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (_) => _AddCustomQaSheet(
        onSave: (question, answer) async {
          final saved = await requireClientFrom(ref)
              .addCustomFormQuestion(question, answer);
          if (!saved) throw StateError('The answer was not saved.');
          if (!mounted) return;
          await _loadQa();
          if (mounted) {
            ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(
                content: Text('Screening answer saved!'),
              ),
            );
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

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Profile'),
        actions: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            child: FilledButton.icon(
              onPressed: _saving || _loading || _loadFailed ? null : _saveForm,
              icon: _saving
                  ? const SizedBox(
                      width: 14,
                      height: 14,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: Colors.white,
                      ),
                    )
                  : const Icon(Icons.check_rounded, size: 18),
              label: Text(_saving ? 'Saving...' : 'Save Profile'),
            ),
          ),
        ],
      ),
      body: ContentFrame(
        maxWidth: 960,
        child: _loading
            ? Center(
                child: CircularProgressIndicator(color: AppTheme.primaryOf(context)),
              )
            : _loadFailed
            ? Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.cloud_off_outlined, size: 40),
                      const SizedBox(height: 12),
                      Text(
                        _msg ?? 'Could not load your profile.',
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 12),
                      FilledButton.icon(
                        onPressed: _load,
                        icon: const Icon(Icons.refresh),
                        label: const Text('Retry loading profile'),
                      ),
                    ],
                  ),
                ),
              )
            : RefreshIndicator(
                onRefresh: _load,
                child: SingleChildScrollView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 12,
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                  if (_msg != null)
                    Container(
                      margin: const EdgeInsets.only(bottom: 12),
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: _isError
                            ? AppTheme.errorSoftOf(context)
                            : AppTheme.successSoftOf(context),
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(
                          color: _isError
                              ? AppTheme.errorOf(context)
                              : AppTheme.successOf(context),
                        ),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            _isError
                                ? Icons.error_outline_rounded
                                : Icons.check_circle_outline_rounded,
                            color: _isError
                                ? AppTheme.errorOf(context)
                                : AppTheme.successOf(context),
                            size: 20,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              _msg!,
                              style: TextStyle(
                                color: _isError
                                    ? AppTheme.errorOf(context)
                                    : AppTheme.successOf(context),
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),

                  Card(
                    clipBehavior: Clip.antiAlias,
                    child: Column(children: [
                    SwitchListTile(
                      title: const Text('Enable live emails and applications'),
                      subtitle: const Text(
                        'Review your details, confirm, then tap Save Profile.',
                      ),
                      value: _liveConfirmed,
                      onChanged: _saving ? null : _changeLivePermission,
                    ),
                    const Divider(height: 1, indent: 16, endIndent: 16),
                    SwitchListTile(
                      title: const Text(
                        'Scheduled autopilot sends real applications',
                      ),
                      subtitle: Text(
                        _liveConfirmed
                            ? 'Off: Full Autopilot only previews. Tap Save Profile after a change.'
                            : 'Turn on live emails and applications first.',
                      ),
                      value: _autopilotSends,
                      onChanged: _saving || !_liveConfirmed
                          ? null
                          : _changeAutopilotSends,
                    ),
                    const Divider(height: 1, indent: 16, endIndent: 16),
                    SwitchListTile(
                      title: const Text('No limit on applications'),
                      subtitle: const Text(
                        'On: every ready LinkedIn and Naukri job is tried, with a short wait between jobs. '
                        'The sites can still set their own limits. Off: at most 100 applications a day.',
                      ),
                      value: _noApplyLimits,
                      onChanged: _saving
                          ? null
                          : (on) => setState(() => _noApplyLimits = on),
                    ),
                    ]),
                  ),
                  const SizedBox(height: 12),
                  _buildAccordion(
                    key: const ValueKey('master-profile-prompt'),
                    icon: Icons.auto_awesome_outlined,
                    iconColor: AppTheme.primaryOf(context),
                    title: 'Master Profile Prompt',
                    onExpansionChanged: (open) {
                      if (open) _loadAdditions();
                    },
                    subtitle: _masterPromptCtrl.text.trim().isEmpty
                        ? 'Add your experience, skills and preferences in one place'
                        : '${_masterPromptCtrl.text.trim().length} / 24000 characters · edit or test answers',
                    children: _buildMasterPromptChildren(),
                  ),

                  const SizedBox(height: 12),

                  _buildAccordion(
                    key: _savedAnswersKey,
                    initiallyExpanded: widget.initialSection == 'answers',
                    icon: Icons.quiz_outlined,
                    iconColor: AppTheme.warnOf(context),
                    title: 'Saved form answers',
                    subtitle: () {
                      final unresolved = _qaList
                          .whereType<Map>()
                          .where((q) => '${q['answer'] ?? ''}'.trim().isEmpty)
                          .length;
                      if (_qaList.isEmpty) {
                        return 'Questions encountered on previous forms that the AI remembers';
                      }
                      return unresolved > 0
                          ? '${_qaList.length} saved · $unresolved waiting for answer'
                          : '${_qaList.length} saved · all answered';
                    }(),
                    children: _buildQaSectionChildren(),
                  ),

                  const SizedBox(height: 12),

                  _buildAccordion(
                    key: const ValueKey('advanced-profile-details'),
                    icon: Icons.tune_rounded,
                    iconColor: AppTheme.textSecondaryOf(context),
                    title: 'Advanced details',
                    subtitle: 'Contact, pay, eligibility, job filters and other individual fields',
                    children: [
                      // Header Explanation Card with Sync Resume option
                      Container(
                        margin: const EdgeInsets.only(bottom: 16),
                        padding: const EdgeInsets.all(16),
                        decoration: BoxDecoration(
                          color: AppTheme.surfaceOf(context),
                          borderRadius: BorderRadius.circular(16),
                          border: Border.all(color: AppTheme.borderOf(context)),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Row(
                              children: [
                                Icon(
                                  Icons.auto_awesome_rounded,
                                  color: AppTheme.textSecondaryOf(context),
                                  size: 24,
                                ),
                                SizedBox(width: 12),
                                Expanded(
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        'Your application facts',
                                        style: TextStyle(
                                          fontSize: 15,
                                          fontWeight: FontWeight.w700,
                                          color: AppTheme.textOf(context),
                                        ),
                                      ),
                                      SizedBox(height: 2),
                                      Text(
                                        'These fields fill gaps in your Master Profile. You can also review suggestions from your resume.',
                                        style: TextStyle(
                                          fontSize: 12.5,
                                          color: AppTheme.textSecondaryOf(context),
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 14),
                            FilledButton.tonalIcon(
                              onPressed: _syncingResume || _loading || _saving
                                  ? null
                                  : _syncResume,
                              icon: _syncingResume
                                  ? SizedBox(
                                      width: 16,
                                      height: 16,
                                      child: CircularProgressIndicator(
                                        strokeWidth: 2,
                                        color: AppTheme.primaryOf(context),
                                      ),
                                    )
                                  : const Icon(Icons.sync_rounded, size: 18),
                              label: Text(
                                _syncingResume
                                    ? 'Reviewing Resume with AI...'
                                    : 'Review suggestions from resume',
                                style: const TextStyle(fontWeight: FontWeight.w600),
                              ),
                              style: FilledButton.styleFrom(
                                padding: const EdgeInsets.symmetric(
                                  vertical: 12,
                                  horizontal: 16,
                                ),
                                backgroundColor: AppTheme.primarySoftOf(context),
                                foregroundColor: AppTheme.primaryOf(context),
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(12),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),

                      // Structured details remain available for clients that use individual fields.
                      _buildAccordion(
                        icon: Icons.payments_outlined,
                        iconColor: AppTheme.textSecondaryOf(context),
                        title: 'Compensation & Notice Period',
                        subtitle:
                            'Current CTC, expected salary, and notice days for ATS',
                        initiallyExpanded: true,
                        children: [
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildTextField(
                                  controller: _currentCtcCtrl,
                                  label: 'Current CTC (INR)',
                                  hint: 'e.g. 600000',
                                  keyboardType: TextInputType.number,
                                  prefixIcon: Icons.currency_rupee_rounded,
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildTextField(
                                  controller: _expectedCtcCtrl,
                                  label: 'Expected CTC (INR)',
                                  hint: 'e.g. 1200000',
                                  keyboardType: TextInputType.number,
                                  prefixIcon: Icons.trending_up_rounded,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildTextField(
                                  controller: _minCtcCtrl,
                                  label: 'Minimum CTC (INR)',
                                  hint: 'e.g. 900000',
                                  keyboardType: TextInputType.number,
                                  prefixIcon: Icons.lock_outline_rounded,
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildTextField(
                                  controller: _noticeDaysCtrl,
                                  label: 'Notice Period (Days)',
                                  hint: 'e.g. 15, 30, 60, 90',
                                  keyboardType: TextInputType.number,
                                  prefixIcon: Icons.calendar_today_rounded,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildDropdown(
                                  label: 'Currently Serving Notice?',
                                  value: _servingNotice,
                                  items: const ['No', 'Yes', 'Immediate'],
                                  onChanged: (v) =>
                                      setState(() => _servingNotice = v ?? ''),
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildTextField(
                                  controller: _lastWorkingDayCtrl,
                                  label: 'Last Working Day (if any)',
                                  hint: 'YYYY-MM-DD',
                                  prefixIcon: Icons.event_available_rounded,
                                ),
                              ),
                            ],
                          ),
                        ],
                      ),

                      const SizedBox(height: 12),

                      // 2. Accordion: Role & Experience
                      _buildAccordion(
                        icon: Icons.work_outline_rounded,
                        iconColor: AppTheme.primaryOf(context),
                        title: 'Current Role & Experience',
                        subtitle: 'Current title, company, years, and target roles',
                        children: [
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildTextField(
                                  controller: _currentTitleCtrl,
                                  label: 'Current Job Title',
                                  hint: 'e.g. DevOps Engineer',
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildTextField(
                                  controller: _currentCompanyCtrl,
                                  label: 'Current Company',
                                  hint: 'e.g. Acme Tech',
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                flex: 1,
                                child: _buildTextField(
                                  controller: _experienceYearsCtrl,
                                  label: 'Total Exp (Years)',
                                  hint: 'e.g. 2.5',
                                  keyboardType: TextInputType.number,
                                  onChanged: (_) => setState(() {
                                    _prefilledExpFromResume = false;
                                  }),
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                flex: 2,
                                child: _buildTextField(
                                  controller: _headlineCtrl,
                                  label: 'Professional Headline',
                                  hint: 'e.g. DevOps & Cloud Engineer',
                                ),
                              ),
                            ],
                          ),
                          ..._buildResumeExperienceHint(context),
                          const SizedBox(height: 12),
                          _buildJobYearsSection(context),
                          const SizedBox(height: 12),
                          _buildTextField(
                            controller: _keywordsCtrl,
                            label: 'Target Job Titles (comma separated)',
                            hint: 'DevOps Engineer, Cloud Engineer, SRE, Platform Engineer',
                            helperText: 'Titles searched and matched on LinkedIn, Naukri, & Career pages',
                          ),
                          const SizedBox(height: 12),
                          _buildTextField(
                            controller: _skillsCtrl,
                            label: 'Core Skills (comma separated)',
                            hint: 'AWS, Docker, Kubernetes, Terraform, CI/CD, Python, Linux',
                            helperText: 'Used to score job match relevance',
                          ),
                        ],
                      ),

                      const SizedBox(height: 12),

                      // 3. Accordion: Location & Contact
                      _buildAccordion(
                        icon: Icons.location_on_outlined,
                        iconColor: AppTheme.textSecondaryOf(context),
                        title: 'Location & Contact Details',
                        subtitle:
                            'Full name, email, phone, and relocation preferences',
                        children: [
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildTextField(
                                  controller: _nameCtrl,
                                  label: 'Full Name',
                                  hint: 'Candidate Name',
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildTextField(
                                  controller: _phoneCtrl,
                                  label: 'Phone Number',
                                  hint: '+91 9876543210',
                                  keyboardType: TextInputType.phone,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _buildTextField(
                            controller: _emailCtrl,
                            label: 'Email Address',
                            hint: 'you@example.com',
                            keyboardType: TextInputType.emailAddress,
                          ),
                          const SizedBox(height: 12),
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildTextField(
                                  controller: _cityCtrl,
                                  label: 'City',
                                  hint: 'Your city',
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildTextField(
                                  controller: _stateCtrl,
                                  label: 'State',
                                  hint: 'State or region',
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildTextField(
                                  controller: _countryCtrl,
                                  label: 'Country',
                                  hint: 'Your country',
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildTextField(
                                  controller: _postalCodeCtrl,
                                  label: 'Postal Code',
                                  hint: 'Postal / ZIP code',
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildDropdown(
                                  label: 'Willing to Relocate?',
                                  value: _willingToRelocate,
                                  items: const [
                                    'Yes',
                                    'No',
                                    'Remote Only',
                                    'Hybrid Only',
                                  ],
                                  onChanged: (v) =>
                                      setState(() => _willingToRelocate = v ?? ''),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _buildTextField(
                            controller: _prefLocationsCtrl,
                            label: 'Preferred Target Locations (comma separated)',
                            hint: 'Any city, state, country, or Remote',
                          ),
                        ],
                      ),

                      const SizedBox(height: 12),

                      // 4. Accordion: Education & Work Eligibility (ATS EEO)
                      _buildAccordion(
                        icon: Icons.school_outlined,
                        iconColor: AppTheme.primaryOf(context),
                        title: 'Education & Work Eligibility',
                        subtitle: 'Education, eligibility and optional demographic answers',
                        children: [
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildTextField(
                                  controller: _degreeCtrl,
                                  label: 'Degree',
                                  hint: 'B.Tech / B.E. / BCA / M.S.',
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildTextField(
                                  controller: _branchCtrl,
                                  label: 'Branch / Major',
                                  hint: 'Computer Science',
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _buildTextField(
                            controller: _universityCtrl,
                            label: 'College / University',
                            hint: 'e.g. Pune University',
                          ),
                          const SizedBox(height: 12),
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildTextField(
                                  controller: _gradYearCtrl,
                                  label: 'Graduation Year',
                                  hint: '2024',
                                  keyboardType: TextInputType.number,
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildTextField(
                                  controller: _gpaCtrl,
                                  label: 'GPA / Percentage',
                                  hint: '8.2 or 78%',
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildDropdown(
                                  label:
                                      'Authorized to work in the country you live in?',
                                  value: _workAuth,
                                  items: const ['Yes', 'No'],
                                  onChanged: (v) =>
                                      setState(() => _workAuth = v ?? ''),
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildDropdown(
                                  label: 'Requires Sponsorship?',
                                  value: _sponsorship,
                                  items: const ['No', 'Yes'],
                                  onChanged: (v) =>
                                      setState(() => _sponsorship = v ?? ''),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          _ResponsiveFields(
                            children: [
                              Expanded(
                                child: _buildDropdown(
                                  label: 'Gender (EEO)',
                                  value: _gender,
                                  items: const [
                                    'Prefer not to say',
                                    'Male',
                                    'Female',
                                    'Non-binary',
                                  ],
                                  onChanged: (v) =>
                                      setState(() => _gender = v ?? ''),
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: _buildDropdown(
                                  label: 'Disability Status',
                                  value: _disability,
                                  items: const ['Prefer not to say', 'No', 'Yes'],
                                  onChanged: (v) =>
                                      setState(() => _disability = v ?? ''),
                                ),
                              ),
                            ],
                          ),
                        ],
                      ),

                      const SizedBox(height: 12),

                      // 5. Accordion: Links & Portfolio
                      _buildAccordion(
                        icon: Icons.link_rounded,
                        iconColor: AppTheme.textSecondaryOf(context),
                        title: 'Social & Portfolio Links',
                        subtitle:
                            'LinkedIn, GitHub, portfolio website, and cover note',
                        children: [
                          _buildTextField(
                            controller: _linkedinCtrl,
                            label: 'LinkedIn Profile URL',
                            hint: 'https://linkedin.com/in/username',
                            prefixIcon: Icons.business_center_rounded,
                          ),
                          const SizedBox(height: 12),
                          _buildTextField(
                            controller: _githubCtrl,
                            label: 'GitHub Profile URL',
                            hint: 'https://github.com/username',
                            prefixIcon: Icons.code_rounded,
                          ),
                          const SizedBox(height: 12),
                          _buildTextField(
                            controller: _portfolioCtrl,
                            label: 'Portfolio / Personal Website',
                            hint: 'https://yourwebsite.com',
                            prefixIcon: Icons.language_rounded,
                          ),
                          const SizedBox(height: 12),
                          _buildTextField(
                            controller: _coverNoteCtrl,
                            label: 'Default Cover Note / Note to Recruiter',
                            hint: 'Hello! I am excited to apply for this role. My resume is attached...',
                            maxLines: 3,
                          ),
                        ],
                      ),

                      const SizedBox(height: 12),

                      // 6. Accordion: Pre-Answered ATS Screening Questions (form_qa)
                      _buildAccordion(
                        key: const ValueKey('screening-answers'),
                        icon: Icons.fact_check_outlined,
                        iconColor: AppTheme.primaryOf(context),
                        title: 'Screening answers',
                        subtitle:
                            'Reusable answers for common application questions',
                        children: _screeningFields(),
                      ),
                      const SizedBox(height: 12),
                      // 7. Accordion: Raw YAML View
                      _buildAccordion(
                        icon: Icons.code_rounded,
                        iconColor: AppTheme.textSecondaryOf(context),
                        title: 'Advanced: Raw YAML File',
                        subtitle:
                            'View and manually edit profile.yaml directly on disk',
                        children: [
                          TextField(
                            controller: _yamlCtrl,
                            maxLines: 15,
                            style: TextStyle(
                              fontFamily: 'monospace',
                              fontSize: 12,
                              height: 1.4,
                              color: AppTheme.textOf(context),
                            ),
                            decoration: const InputDecoration(
                              hintText: '# YAML profile contents',
                            ),
                          ),
                          const SizedBox(height: 12),
                          Row(
                            mainAxisAlignment: MainAxisAlignment.end,
                            children: [
                              OutlinedButton.icon(
                                icon: const Icon(Icons.refresh_rounded, size: 16),
                                label: const Text('Save form & refresh YAML'),
                                onPressed: _saving ? null : _saveForm,
                              ),
                              const SizedBox(width: 8),
                              FilledButton.icon(
                                icon: const Icon(Icons.save_rounded, size: 16),
                                label: const Text('Save Raw YAML'),
                                onPressed: _saving ? null : _saveRawYaml,
                              ),
                            ],
                          ),
                        ],
                      ),

                    ],
                  ),

                  const SizedBox(height: 32),
                    ],
                  ),
                ),
              ),
      ),
    );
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
            'Draft ready. Review it and tap Save Profile to keep it.',
          ),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _msg = 'Could not generate Master Profile Prompt: $e';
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
      setState(() => _previewResult = {
        'status': 'needs_user',
        'missing_reason': '$e',
      });
    } finally {
      if (mounted) setState(() => _previewingQa = false);
    }
  }

  List<Widget> _buildMasterPromptChildren() {
    final preview = _previewResult;
    final muted = AppTheme.textSecondaryOf(context);
    return [
      Text(
        'Enter one fact per line, such as “AWS: 1 year” or “Notice period: 30 days”. '
        'Test a question before saving. Your AI provider can draft longer answers. '
        'Keep passwords and codes out of your profile.',
        style: TextStyle(fontSize: 12, color: muted),
      ),
      const SizedBox(height: 12),
      _buildTextField(
        controller: _briefNoteCtrl,
        label: 'Optional quick note for generator',
        hint:
            'e.g. 3 yrs AWS/EKS/Terraform, notice 30d negotiable, ok with hybrid, CTC in INR LPA...',
        maxLines: 2,
      ),
      const SizedBox(height: 8),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          FilledButton.icon(
            key: const ValueKey('generate-master-prompt'),
            onPressed: (_generatingMaster || _saving)
                ? null
                : _generateMasterPrompt,
            icon: _generatingMaster
                ? const SizedBox(
                    width: 14,
                    height: 14,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.auto_awesome_rounded, size: 16),
            label: Text(
              _masterPromptCtrl.text.trim().isEmpty
                  ? 'Generate from resume'
                  : 'Merge from resume',
            ),
          ),
        ],
      ),
      if (_missingMasterItems.isNotEmpty) ...[
        const SizedBox(height: 10),
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: AppTheme.warnOf(context).withValues(alpha: 0.1),
            borderRadius: BorderRadius.circular(10),
          ),
          child: Text(
            'Optional details to review\n• ${_missingMasterItems.join('\n• ')}',
            style: TextStyle(fontSize: 12, color: AppTheme.textOf(context)),
          ),
        ),
      ],
      const SizedBox(height: 12),
      _buildTextField(
        controller: _masterPromptCtrl,
        label: 'Master Profile Prompt',
        hint:
            'Tap Generate from resume above, or paste your structured profile facts here...',
        helperText:
            'Tap Save Profile to use these changes in applications.',
        maxLines: 8,
        onChanged: (_) => setState(() {
          _previewResult = null;
          _missingMasterItems = const [];
        }),
      ),
      const SizedBox(height: 14),
      Row(
        children: [
          Expanded(
            child: TextField(
              controller: _previewQuestionCtrl,
              minLines: 1,
              maxLines: 5,
              onChanged: (_) => setState(() => _previewResult = null),
              enabled: !_previewingQa,
              decoration: const InputDecoration(
                labelText: 'Test a question',
                hintText: 'e.g. Describe a cloud challenge you solved',
              ),
            ),
          ),
          const SizedBox(width: 8),
          OutlinedButton(
            key: const ValueKey('preview-master-prompt'),
            onPressed: _previewingQa || _previewQuestionCtrl.text.trim().isEmpty
                ? null
                : _previewMasterPrompt,
            child: _previewingQa
                ? const SizedBox(
                    width: 14,
                    height: 14,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Text('Test'),
          ),
        ],
      ),
      if (preview != null) ...[
        const SizedBox(height: 8),
        Container(
          width: double.infinity,
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: (preview['status'] == 'answered'
                    ? AppTheme.successOf(context)
                    : AppTheme.warnOf(context))
                .withValues(alpha: 0.1),
            borderRadius: BorderRadius.circular(10),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                preview['status'] == 'answered'
                    ? 'Answer'
                    : 'Needs your input',
                style: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                preview['status'] == 'answered'
                    ? '${preview['answer'] ?? ''}'
                    : '${preview['missing_reason'] ?? 'Not stated in Master Profile Prompt.'}',
                style: const TextStyle(fontSize: 12),
              ),
              if ('${preview['source_quote'] ?? ''}'.isNotEmpty) ...[
                const SizedBox(height: 4),
                Text(
                  'Based on ${preview['source_quote']}',
                  style: TextStyle(fontSize: 11, color: muted),
                ),
              ],
            ],
          ),
        ),
      ],
      const SizedBox(height: 12),
      ExpansionTile(
        tilePadding: EdgeInsets.zero,
        title: Text(
          'Learned global answers (${_learnedAdditions.length})',
          style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
        ),
        subtitle: Text(
          _loadingAdditions
              ? 'Loading...'
              : 'Synced live from Saved form answers (employer-specific rows stay isolated)',
          style: TextStyle(fontSize: 11, color: muted),
        ),
        children: _learnedAdditions.isEmpty
            ? [
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: Text(
                      'No global learned answers yet.',
                      style: TextStyle(fontSize: 12, color: muted),
                    ),
                  ),
                ),
              ]
            : _learnedAdditions
                .take(15)
                .map(
                  (item) => ListTile(
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    title: Text(
                      '${item['question'] ?? ''}',
                      style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                    ),
                    subtitle: Text(
                      '${item['answer'] ?? ''}',
                      style: TextStyle(fontSize: 12, color: muted),
                    ),
                  ),
                )
                .toList(),
      ),
    ];
  }

  Widget _buildAccordion({
    Key? key,
    required IconData icon,
    required Color iconColor,
    required String title,
    required String subtitle,
    required List<Widget> children,
    bool initiallyExpanded = false,
    ValueChanged<bool>? onExpansionChanged,
  }) {
    return Card(
      key: key,
      color: AppTheme.surfaceOf(context),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(20),
        side: BorderSide(color: AppTheme.borderOf(context)),
      ),
      clipBehavior: Clip.antiAlias,
      child: Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          backgroundColor: AppTheme.primarySoftOf(context).withValues(alpha: .26),
          initiallyExpanded: initiallyExpanded,
          onExpansionChanged: onExpansionChanged,
          tilePadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
          childrenPadding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
          leading: Container(
            padding: const EdgeInsets.all(8),
            decoration: BoxDecoration(
              color: iconColor.withValues(alpha: 0.10),
              borderRadius: BorderRadius.circular(13),
            ),
            child: Icon(icon, color: iconColor, size: 20),
          ),
          title: Text(
            title,
            style: TextStyle(
              fontWeight: FontWeight.w800,
              fontSize: 15,
              color: AppTheme.textOf(context),
            ),
          ),
          subtitle: Text(
            subtitle,
            style: TextStyle(fontSize: 12, color: AppTheme.textSecondaryOf(context)),
          ),
          children: children,
        ),
      ),
    );
  }

  Widget _buildTextField({
    required TextEditingController controller,
    required String label,
    String? hint,
    String? helperText,
    TextInputType keyboardType = TextInputType.text,
    IconData? prefixIcon,
    int maxLines = 1,
    ValueChanged<String>? onChanged,
  }) {
    return TextField(
      controller: controller,
      enabled: !_saving && !_syncingResume,
      onChanged: (value) {
        if (_fieldErrors.containsKey(controller)) {
          setState(() => _fieldErrors.remove(controller));
        }
        onChanged?.call(value);
      },
      keyboardType: keyboardType,
      maxLines: maxLines,
      style: TextStyle(fontSize: 14, color: AppTheme.textOf(context)),
      decoration: InputDecoration(
        labelText: label,
        errorText: _fieldErrors[controller],
        errorMaxLines: 3,
        hintText: hint,
        helperText: helperText,
        helperMaxLines: 2,
        prefixIcon: prefixIcon != null
            ? Icon(prefixIcon, size: 18, color: AppTheme.textMutedOf(context))
            : null,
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
    if (_prefilledExpFromResume && _experienceYearsCtrl.text.trim() == est) {
      return [
        const SizedBox(height: 6),
        Text(
          'Pre-filled from your resume$internNote. Not saved until you tap Save Profile.',
          style: TextStyle(
            fontSize: 12,
            color: AppTheme.textSecondaryOf(context),
          ),
        ),
      ];
    }
    return [
      const SizedBox(height: 6),
      Wrap(
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 8,
        children: [
          Text(
            resumeExperienceLabel(est, internNote),
            style: TextStyle(
              fontSize: 12,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
          TextButton(
            onPressed: (_saving || _syncingResume)
                ? null
                : () => setState(() {
                    _experienceYearsCtrl.text = est;
                    _prefilledExpFromResume = false;
                  }),
            style: TextButton.styleFrom(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
              minimumSize: Size.zero,
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
            child: const Text('Use this'),
          ),
        ],
      ),
    ];
  }

  Widget _buildJobYearsSection(BuildContext context) {
    final isRange = _jobYearsMode == 'range';
    final curYears = num.tryParse(_experienceYearsCtrl.text.trim());
    final autoMax = (curYears != null && curYears.isFinite && curYears >= 0)
        ? _fmtExpValue(curYears + 2)
        : '';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Experience of jobs you want',
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: AppTheme.textOf(context),
          ),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            ChoiceChip(
              label: const Text('Auto (from your years)'),
              selected: _jobYearsMode == 'auto',
              onSelected: (_saving || _syncingResume)
                  ? null
                  : (selected) {
                      if (!selected) return;
                      setState(() {
                        _jobYearsMode = 'auto';
                        _fieldErrors.remove(_minJobYearsCtrl);
                        _fieldErrors.remove(_maxJobYearsCtrl);
                      });
                    },
            ),
            ChoiceChip(
              label: const Text('Pick a range'),
              selected: isRange,
              onSelected: (_saving || _syncingResume)
                  ? null
                  : (selected) {
                      if (!selected) return;
                      setState(() {
                        _jobYearsMode = 'range';
                        if (_minJobYearsCtrl.text.trim().isEmpty &&
                            _maxJobYearsCtrl.text.trim().isEmpty) {
                          _minJobYearsCtrl.text = '0';
                          final years = curYears != null && curYears.isFinite && curYears >= 0
                              ? curYears
                              : 0;
                          _maxJobYearsCtrl.text = _fmtExpValue((years + 2).clamp(0, 30));
                        }
                      });
                    },
            ),
          ],
        ),
        const SizedBox(height: 8),
        if (!isRange)
          Text(
            _jobYearsMode == 'legacy'
                ? 'Using your current limit. Pick one to change it.'
                : autoMax.isNotEmpty
                    ? 'Shows jobs up to $autoMax years (your years + 2).'
                    : 'Shows jobs up to your years + 2.',
            style: TextStyle(
              fontSize: 12,
              color: AppTheme.textSecondaryOf(context),
            ),
          )
        else ...[
          const Text('Leave one limit blank for an open-ended range.'),
          const SizedBox(height: 8),
          Row(
            children: [
              Text(
                'from',
                style: TextStyle(
                  fontSize: 13,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: _buildTextField(
                  controller: _minJobYearsCtrl,
                  label: 'Min years',
                  hint: '0',
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                ),
              ),
              const SizedBox(width: 8),
              Text(
                'to',
                style: TextStyle(
                  fontSize: 13,
                  color: AppTheme.textSecondaryOf(context),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: _buildTextField(
                  controller: _maxJobYearsCtrl,
                  label: 'Max years',
                  hint: '30',
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                ),
              ),
              const SizedBox(width: 8),
              Text(
                'years',
                style: TextStyle(
                  fontSize: 13,
                  color: AppTheme.textSecondaryOf(context),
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
    final labels = <String, String>{
      'nationality': 'Nationality',
      'earliest_start_date': 'Earliest start date (YYYY-MM-DD)',
      'willing_to_travel_percent': 'Willing to travel (%)',
      'how_did_you_hear': 'How did you hear about the job?',
      'languages': 'Languages (comma separated)',
      'reason_for_change': 'Reason for change',
    };
    return [
      const Text(
        'Leave unknown answers blank. Total experience, notice days, current company, title, location and relocation are edited in the existing profile sections.',
      ),
      const SizedBox(height: 12),
      for (final entry in labels.entries) ...[
        _buildTextField(
          controller: _screeningText[entry.key]!,
          label: entry.value,
          keyboardType: entry.key == 'willing_to_travel_percent'
              ? const TextInputType.numberWithOptions(decimal: true)
              : TextInputType.text,
        ),
        const SizedBox(height: 12),
      ],
      _buildDropdown(
        label: 'Preferred work mode',
        helperText: "Any lets the bot pick the job's own work mode.",
        value: _screeningChoices['work_mode'] ?? '',
        items: const ['remote', 'hybrid', 'onsite', 'any'],
        onChanged: (v) =>
            setState(() => _screeningChoices['work_mode'] = v ?? ''),
      ),
      const SizedBox(height: 12),
      for (final entry in _screeningBooleans.entries) ...[
        _buildDropdown(
          label: entry.value,
          helperText: entry.key == 'previously_employed_here'
              ? 'The bot checks past employers for each company using your work history. This answer is used only when your work history is empty.'
              : null,
          value: _screeningChoices[entry.key] ?? '',
          items: const ['Yes', 'No'],
          onChanged: (v) =>
              setState(() => _screeningChoices[entry.key] = v ?? ''),
        ),
        const SizedBox(height: 12),
      ],
      const Text(
        'Skill experience (years)',
        style: TextStyle(fontWeight: FontWeight.w600),
      ),
      const SizedBox(height: 8),
      for (final row in _skillRows) ...[
        Row(
          key: ObjectKey(row.$1),
          children: [
            Expanded(
              flex: 2,
              child: _buildTextField(controller: row.$1, label: 'Skill'),
            ),
            const SizedBox(width: 8),
            Expanded(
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
              icon: const Icon(Icons.remove_circle_outline),
            ),
          ],
        ),
        const SizedBox(height: 8),
      ],
      TextButton.icon(
        key: const ValueKey('add-screening-skill'),
        onPressed: _saving
            ? null
            : () => setState(
                () => _skillRows.add((
                  TextEditingController(),
                  TextEditingController(),
                )),
              ),
        icon: const Icon(Icons.add),
        label: const Text('Add skill'),
      ),
    ];
  }

  Widget _buildDropdown({
    required String label,
    String? helperText,
    required String value,
    required List<String> items,
    required ValueChanged<String?> onChanged,
  }) {
    final options = <String>{'', ...items, if (value.isNotEmpty) value};
    final validValue = value;
    return DropdownButtonFormField<String>(
      key: ValueKey('$label:$validValue'),
      initialValue: validValue,
      isExpanded: true,
      decoration: InputDecoration(
        labelText: label,
        helperText: helperText,
        helperMaxLines: 4,
      ),
      dropdownColor: AppTheme.surfaceOf(context),
      items: options
          .map(
            (e) => DropdownMenuItem(
              value: e,
              child: Text(
                e.isEmpty ? 'Not provided' : e,
                style: TextStyle(
                  fontSize: 13,
                  color: AppTheme.textOf(context),
                ),
              ),
            ),
          )
          .toList(),
      onChanged: _saving || _syncingResume ? null : onChanged,
    );
  }

  Future<void> _changeQa(
    Future<bool> Function() change,
    String failure,
  ) async {
    if (!mounted || _qaBusy) return;
    setState(() => _qaBusy = true);
    try {
      if (!await change()) throw StateError(failure);
      if (mounted) await _loadQa();
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('$error')),
        );
      }
    } finally {
      if (mounted) setState(() => _qaBusy = false);
    }
  }

  Future<void> _editQa(int id, String question, String answer, {bool requiresCountry = false}) async {
    final formKey = GlobalKey<FormState>();
    var value = answer;
    var country = '';
    final edited = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: AppTheme.surfaceOf(context),
        title: const Text('Update Answer'),
        content: Form(
          key: formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(question),
              const SizedBox(height: 12),
              TextFormField(
                initialValue: answer,
                decoration: const InputDecoration(labelText: 'Answer'),
                onChanged: (text) => value = text,
                validator: (text) => (text ?? '').trim().isEmpty
                    ? 'Enter an answer'
                    : null,
              ),
              if (requiresCountry)
                TextFormField(
                  decoration: const InputDecoration(labelText: 'Country of employment'),
                  onChanged: (text) => country = text,
                  validator: (text) => (text ?? '').trim().isEmpty
                      ? 'Enter a country'
                      : null,
                ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () {
              if (formKey.currentState!.validate()) {
                Navigator.pop(ctx, value.trim());
              }
            },
            child: const Text('Save'),
          ),
        ],
      ),
    );
    if (edited == null || !mounted) return;
    await _changeQa(
      () => requireClientFrom(ref).answerFormQuestion(
        id,
        edited,
        country: requiresCountry ? country.trim() : null,
      ),
      'The answer was not saved.',
    );
  }

  Future<void> _deleteQa(int id, String question) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: AppTheme.surfaceOf(context),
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

  List<Widget> _buildQaSectionChildren() {
    final total = _qaList.length;
    final unresolvedCount = _qaList
        .whereType<Map>()
        .where((q) => '${q['answer'] ?? ''}'.trim().isEmpty)
        .length;
    final answeredCount = total - unresolvedCount;
    final query = _qaQuery.trim().toLowerCase();
    final filtered = _qaList.whereType<Map>().where((q) {
      final hasAnswer = '${q['answer'] ?? ''}'.trim().isNotEmpty;
      if (_qaFilter == 'unresolved' && hasAnswer) return false;
      if (_qaFilter == 'answered' && !hasAnswer) return false;
      if (query.isEmpty) return true;
      final hay = '${q['question'] ?? ''} ${q['context'] ?? ''} ${q['company'] ?? ''} ${q['answer'] ?? ''}'
          .toLowerCase();
      return hay.contains(query);
    }).toList();

    final grouped = <String, List<Map>>{};
    for (final q in filtered) {
      final rawCompany = '${q['company'] ?? ''}'.trim();
      final rawScope = '${q['scope'] ?? rawCompany}'.trim();
      final group = rawScope.isEmpty
          ? 'General (All companies)'
          : rawScope == '__unknown_company__'
              ? 'Company unknown'
              : rawCompany.isNotEmpty
                  ? rawCompany
                  : rawScope;
      grouped.putIfAbsent(group, () => []).add(q);
    }

    final groupEntries = grouped.entries.toList()
      ..sort((a, b) {
        final aPending =
            a.value.where((q) => '${q['answer'] ?? ''}'.trim().isEmpty).length;
        final bPending =
            b.value.where((q) => '${q['answer'] ?? ''}'.trim().isEmpty).length;
        if (aPending != bPending) return bPending.compareTo(aPending);
        return a.key.toLowerCase().compareTo(b.key.toLowerCase());
      });

    Widget filterChip(String value, String label) {
      final selected = _qaFilter == value;
      return ChoiceChip(
        key: ValueKey('qa-filter-$value'),
        label: Text(label),
        selected: selected,
        visualDensity: VisualDensity.compact,
        onSelected: (_) => setState(() => _qaFilter = value),
      );
    }

    return [
      Wrap(
        alignment: WrapAlignment.spaceBetween,
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 8,
        runSpacing: 4,
        children: [
          Text(
            '$total Saved Questions',
            style: TextStyle(
              fontWeight: FontWeight.w600,
              fontSize: 13,
              color: AppTheme.textSecondaryOf(context),
            ),
          ),
          TextButton.icon(
            icon: const Icon(Icons.add_rounded, size: 18),
            label: const Text('Add Answer'),
            onPressed: _showAddCustomQaModal,
          ),
        ],
      ),
      if (_loadingQa)
        const Center(
          child: Padding(
            padding: EdgeInsets.all(12),
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
        )
      else if (_qaList.isEmpty)
        Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: AppTheme.surfaceOf(context),
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: AppTheme.borderOf(context)),
          ),
          child: Text(
            'No custom screening questions recorded yet. Tap "Add Answer" to pre-fill answers to tricky ATS screening questions.',
            style: TextStyle(
              fontSize: 12.5,
              color: AppTheme.textMutedOf(context),
            ),
          ),
        )
      else ...[
        TextField(
          key: const ValueKey('qa-search-field'),
          decoration: InputDecoration(
            isDense: true,
            prefixIcon: const Icon(Icons.search_rounded, size: 18),
            hintText: 'Search questions or company...',
            border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(10),
            ),
          ),
          onChanged: (v) => setState(() => _qaQuery = v),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 8,
          runSpacing: 6,
          children: [
            filterChip('all', 'All ($total)'),
            filterChip('unresolved', 'Waiting ($unresolvedCount)'),
            filterChip('answered', 'Answered ($answeredCount)'),
          ],
        ),
        const SizedBox(height: 8),
        if (groupEntries.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 12),
            child: Text(
              'No questions match your filter.',
              style: TextStyle(
                fontSize: 12.5,
                color: AppTheme.textMutedOf(context),
              ),
            ),
          )
        else
          for (final entry in groupEntries)
            () {
              final pending = entry.value
                  .where((q) => '${q['answer'] ?? ''}'.trim().isEmpty)
                  .length;
              final autoExpand =
                  query.isNotEmpty || _qaFilter == 'unresolved';
              return ExpansionTile(
                key: ValueKey('qa-group-${entry.key}-$_qaFilter-$query'),
                tilePadding: const EdgeInsets.symmetric(horizontal: 6),
                initiallyExpanded: autoExpand,
                title: Text(
                  entry.key,
                  style: TextStyle(
                    fontWeight: FontWeight.w600,
                    fontSize: 13.5,
                    color: AppTheme.textOf(context),
                  ),
                ),
                subtitle: Text(
                  pending > 0
                      ? '${entry.value.length} questions · $pending waiting'
                      : '${entry.value.length} answered',
                  style: TextStyle(
                    fontSize: 12,
                    color: pending > 0
                        ? AppTheme.warnOf(context)
                        : AppTheme.textSecondaryOf(context),
                  ),
                ),
                children: [
                  for (final q in entry.value) _buildQaItem(q),
                ],
              );
            }(),
      ],
    ];
  }

  Widget _buildQaItem(dynamic q) {
    final qMap = q as Map<String, dynamic>;
    final question = questionLabel(qMap);
    final answer = '${qMap['answer'] ?? ''}';
    final qid = qMap['id'] as int;
    final company = '${qMap['company'] ?? ''}'.trim();
    final scope = '${qMap['scope'] ?? company}'.trim();
    final scopeLabel = scope.isEmpty
        ? 'All companies'
        : scope == '__unknown_company__'
            ? 'Company unknown'
            : company.isNotEmpty ? company : scope;

    return Container(
      key: ValueKey('saved-question-$qid'),
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: AppTheme.surfaceOf(context),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: AppTheme.borderOf(context)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            question,
            style: TextStyle(
              fontWeight: FontWeight.w600,
              fontSize: 13,
              color: AppTheme.textOf(context),
            ),
          ),
          const SizedBox(height: 4),
          Chip(
            label: Text(scopeLabel, overflow: TextOverflow.ellipsis),
            visualDensity: VisualDensity.compact,
          ),
          Text(
            answer.isNotEmpty
                ? 'Answer: $answer'
                : 'Waiting for answer (unresolved)',
            style: TextStyle(
              fontSize: 12,
              fontWeight: answer.isNotEmpty
                  ? FontWeight.normal
                  : FontWeight.w600,
              color: answer.isNotEmpty
                  ? AppTheme.textSecondaryOf(context)
                  : AppTheme.warnOf(context),
            ),
          ),
          Wrap(
            spacing: 8,
            children: [
              TextButton.icon(
                icon: const Icon(Icons.edit_rounded, size: 16),
                label: const Text('Edit'),
                onPressed: _qaBusy
                    ? null
                    : () => _editQa(qid, question, answer, requiresCountry: qMap['requires_country'] == true),
              ),
              TextButton.icon(
                icon: const Icon(Icons.delete_outline_rounded, size: 16),
                label: const Text('Delete'),
                onPressed: _qaBusy ? null : () => _deleteQa(qid, question),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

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
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.only(
        left: 20,
        right: 20,
        top: 20,
        bottom: MediaQuery.of(context).viewInsets.bottom + 20,
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  Icons.help_outline_rounded,
                  color: AppTheme.primaryOf(context),
                  size: 22,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Pre-Answer ATS Question',
                    style: TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w700,
                      color: AppTheme.textOf(context),
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Close',
                  icon: const Icon(Icons.close_rounded),
                  onPressed: () => Navigator.pop(context),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Text(
              'Save reusable candidate facts, such as your notice period or total experience. Answer employer-specific screening questions from their pending request.',
              style: TextStyle(fontSize: 13, color: AppTheme.textSecondaryOf(context)),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _qCtrl,
              onChanged: (_) {
                if (_qError != null) setState(() => _qError = null);
              },
              decoration: InputDecoration(
                labelText: 'Question or Field Label',
                hintText: 'e.g. Notice period (days)',
                errorText: _qError,
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _aCtrl,
              onChanged: (_) {
                if (_aError != null) setState(() => _aError = null);
              },
              decoration: InputDecoration(
                labelText: 'Your Saved Answer',
                hintText: 'e.g. 30',
                errorText: _aError,
              ),
            ),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                onPressed: _submit,
                child: const Text('Save Answer'),
              ),
            ),
          ],
        ),
      ),
    );
  }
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
              const SizedBox(height: 12)
            else
              child,
        ],
      );
    },
  );
}
