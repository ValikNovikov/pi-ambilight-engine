"""Shared validated settings; no hardware or network dependencies."""
import copy
import json
import os
import stat
import tempfile
from pathlib import Path

PATH = Path.home() / '.config' / 'ambilight-dashboard' / 'settings.json'

SCHEMA = {'COLOR_ALGORITHM': {'group': 'Color',
                     'label': 'Алгоритм',
                     'kind': 'choice',
                     'options': ['CINEMATIC', 'LEGACY']},
 'SATURATION_BOOST': {'group': 'Color',
                      'label': 'Насиченість (Manual)',
                      'kind': 'number',
                      'min': 0,
                      'max': 2,
                      'step': 0.05},
 'HUE_SHIFT': {'group': 'Color',
               'label': 'Зсув відтінку (OpenCV)',
               'kind': 'number',
               'min': -90,
               'max': 90,
               'step': 1},
 'CINEMATIC_DOMINANCE': {'group': 'Color',
                         'label': 'Домінантність (Manual)',
                         'kind': 'number',
                         'min': 0,
                         'max': 1,
                         'step': 0.05},
 'EMA_ALPHA': {'group': 'Color',
               'label': 'EMA (Manual)',
               'kind': 'number',
               'min': 0.01,
               'max': 1,
               'step': 0.01},
 'COLOR_TRANSITION_MS': {'group': 'Color',
                         'label': 'Перехід Manual, мс',
                         'kind': 'number',
                         'min': 30,
                         'max': 2000,
                         'step': 1},
 'CHANGE_THRESHOLD': {'group': 'Color',
                      'label': 'Поріг RGB',
                      'kind': 'number',
                      'min': 0,
                      'max': 50,
                      'step': 1},
 'ADAPTIVE_COLOR_SMOOTHING': {'group': 'Color', 'label': 'Адаптивне згладжування', 'kind': 'bool'},
 'ADAPTIVE_COLOR_LOW_DELTA': {'group': 'Color',
                              'label': 'Низький поріг RGB',
                              'kind': 'number',
                              'min': 0,
                              'max': 440,
                              'step': 1},
 'ADAPTIVE_COLOR_HIGH_DELTA': {'group': 'Color',
                               'label': 'Високий поріг RGB',
                               'kind': 'number',
                               'min': 1,
                               'max': 442,
                               'step': 1},
 'ADAPTIVE_COLOR_SLOW_FACTOR': {'group': 'Color',
                                'label': 'Коефіцієнт повільного EMA',
                                'kind': 'number',
                                'min': 0.01,
                                'max': 1,
                                'step': 0.01},
 'ADAPTIVE_COLOR_FAST_ALPHA': {'group': 'Color',
                               'label': 'Швидкий EMA (Manual)',
                               'kind': 'number',
                               'min': 0.01,
                               'max': 1,
                               'step': 0.01},
 'ADAPTIVE_BRIGHTNESS_ENABLED': {'group': 'Brightness', 'label': 'Адаптивна яскравість', 'kind': 'bool'},
 'YEELIGHT_BRIGHTNESS_MIN': {'group': 'Brightness',
                             'label': 'Мінімум, %',
                             'kind': 'number',
                             'min': 1,
                             'max': 100,
                             'step': 1},
 'YEELIGHT_BRIGHTNESS_MAX': {'group': 'Brightness',
                             'label': 'Максимум, %',
                             'kind': 'number',
                             'min': 1,
                             'max': 100,
                             'step': 1},
 'SCREEN_BRIGHTNESS_INPUT_MIN': {'group': 'Brightness',
                                 'label': 'Нижня межа камери',
                                 'kind': 'number',
                                 'min': 0,
                                 'max': 254,
                                 'step': 1},
 'SCREEN_BRIGHTNESS_INPUT_MAX': {'group': 'Brightness',
                                 'label': 'Верхня межа камери',
                                 'kind': 'number',
                                 'min': 1,
                                 'max': 255,
                                 'step': 1},
 'BRIGHTNESS_EMA_ALPHA': {'group': 'Brightness',
                          'label': 'EMA зростання',
                          'kind': 'number',
                          'min': 0.01,
                          'max': 1,
                          'step': 0.01},
 'BRIGHTNESS_EMA_FALL': {'group': 'Brightness',
                         'label': 'EMA спадання',
                         'kind': 'number',
                         'min': 0.01,
                         'max': 1,
                         'step': 0.01},
 'BRIGHTNESS_CHANGE_THRESHOLD': {'group': 'Brightness',
                                 'label': 'Поріг яскравості',
                                 'kind': 'number',
                                 'min': 1,
                                 'max': 30,
                                 'step': 1},
 'BRIGHTNESS_TRANSITION_MS': {'group': 'Brightness',
                              'label': 'Перехід, мс',
                              'kind': 'number',
                              'min': 30,
                              'max': 2000,
                              'step': 1},
 'SMART_DARK_MODE': {'group': 'Dark & Scene', 'label': 'Smart Dark Mode', 'kind': 'bool'},
 'DARK_BRIGHTNESS_THRESHOLD': {'group': 'Dark & Scene',
                               'label': 'Поріг темряви',
                               'kind': 'number',
                               'min': 0,
                               'max': 254,
                               'step': 1},
 'BRIGHTNESS_RESTORE_THRESHOLD': {'group': 'Dark & Scene',
                                  'label': 'Поріг повернення',
                                  'kind': 'number',
                                  'min': 1,
                                  'max': 255,
                                  'step': 1},
 'DARK_HOLD_SECONDS': {'group': 'Dark & Scene',
                       'label': 'Затримка Legacy, с',
                       'kind': 'number',
                       'min': 0.05,
                       'max': 30,
                       'step': 0.05},
 'SMART_DARK_POWER_OFF_SECONDS': {'group': 'Dark & Scene',
                                  'label': 'Затримка вимкнення, с',
                                  'kind': 'number',
                                  'min': 0.05,
                                  'max': 30,
                                  'step': 0.05},
 'SMART_DARK_RESTORE_SECONDS': {'group': 'Dark & Scene',
                                'label': 'Затримка увімкнення, с',
                                'kind': 'number',
                                'min': 0,
                                'max': 30,
                                'step': 0.05},
 'SCENE_CHANGE_DETECTION': {'group': 'Dark & Scene', 'label': 'Розпізнавання зміни сцени', 'kind': 'bool'},
 'SCENE_CHANGE_PIXEL_DELTA': {'group': 'Dark & Scene',
                              'label': 'Поріг пікселя',
                              'kind': 'number',
                              'min': 1,
                              'max': 255,
                              'step': 1},
 'SCENE_CHANGE_MIN_MEAN_DELTA': {'group': 'Dark & Scene',
                                 'label': 'Середня різниця',
                                 'kind': 'number',
                                 'min': 1,
                                 'max': 255,
                                 'step': 1},
 'SCENE_CHANGE_MIN_CHANGED_RATIO': {'group': 'Dark & Scene',
                                    'label': 'Частка змінених пікселів',
                                    'kind': 'number',
                                    'min': 0.01,
                                    'max': 1,
                                    'step': 0.01},
 'SCENE_CHANGE_COOLDOWN_SECONDS': {'group': 'Dark & Scene',
                                   'label': 'Cooldown, с',
                                   'kind': 'number',
                                   'min': 0,
                                   'max': 5,
                                   'step': 0.05},
 'SCENE_CHANGE_COLOR_ALPHA': {'group': 'Dark & Scene',
                              'label': 'EMA зміни сцени Manual',
                              'kind': 'number',
                              'min': 0.01,
                              'max': 1,
                              'step': 0.01},
 'SCENE_CHANGE_TRANSITION_MS': {'group': 'Dark & Scene',
                                'label': 'Перехід сцени Manual, мс',
                                'kind': 'number',
                                'min': 30,
                                'max': 2000,
                                'step': 1},
 'PROCESS_FPS': {'group': 'Camera',
                 'label': 'Ліміт обробки FPS (не FPS сенсора)',
                 'kind': 'number',
                 'min': 1,
                 'max': 30,
                 'step': 1},
 'CAMERA_COLOR_CALIBRATION': {
     'group': 'Camera',
     'label': 'Camera Color Calibration (IMX219 NoIR)',
     'kind': 'bool'},
 'YEELIGHT_BLUE_PROTECTION': {
     'group': 'Camera',
     'label': 'Yeelight Blue Protection',
     'kind': 'bool'},
 'CROP_X': {'group': 'Camera', 'label': 'Crop X', 'kind': 'number', 'min': 0, 'max': 1279, 'step': 1},
 'CROP_Y': {'group': 'Camera', 'label': 'Crop Y', 'kind': 'number', 'min': 0, 'max': 719, 'step': 1},
 'CROP_WIDTH': {'group': 'Camera', 'label': 'Crop width', 'kind': 'number', 'min': 2, 'max': 1280, 'step': 1},
 'CROP_HEIGHT': {'group': 'Camera',
                 'label': 'Crop height',
                 'kind': 'number',
                 'min': 2,
                 'max': 720,
                 'step': 1},
 'AUTO_HUE_PROFILES': {'group': 'Profiles',
                       'label': 'Автоматично за Hue (вимкнено = Manual)',
                       'kind': 'bool'},
 'video.algorithm': {'group': 'Cinema',
                     'label': 'Алгоритм',
                     'kind': 'choice',
                     'options': ['CINEMATIC', 'LEGACY']},
 'video.dominance': {'group': 'Cinema',
                     'label': 'Домінантність',
                     'kind': 'number',
                     'min': 0,
                     'max': 1,
                     'step': 0.05},
 'video.saturation': {'group': 'Cinema',
                      'label': 'Насиченість',
                      'kind': 'number',
                      'min': 0,
                      'max': 2,
                      'step': 0.05},
 'video.ema': {'group': 'Cinema', 'label': 'EMA', 'kind': 'number', 'min': 0.01, 'max': 1, 'step': 0.01},
 'video.max_brightness': {'group': 'Cinema',
                          'label': 'Ліміт яскравості, %',
                          'kind': 'number',
                          'min': 1,
                          'max': 100,
                          'step': 1},
 'video.transition_ms': {'group': 'Cinema',
                         'label': 'Перехід, мс',
                         'kind': 'number',
                         'min': 30,
                         'max': 2000,
                         'step': 1},
 'video.fast_alpha': {'group': 'Cinema',
                      'label': 'Швидкий EMA',
                      'kind': 'number',
                      'min': 0.01,
                      'max': 1,
                      'step': 0.01},
 'video.scene_alpha': {'group': 'Cinema',
                       'label': 'EMA зміни сцени',
                       'kind': 'number',
                       'min': 0.01,
                       'max': 1,
                       'step': 0.01},
 'video.scene_transition_ms': {'group': 'Cinema',
                               'label': 'Перехід сцени, мс',
                               'kind': 'number',
                               'min': 30,
                               'max': 2000,
                               'step': 1},
 'game.algorithm': {'group': 'Gaming',
                    'label': 'Алгоритм',
                    'kind': 'choice',
                    'options': ['CINEMATIC', 'LEGACY']},
 'game.dominance': {'group': 'Gaming',
                    'label': 'Домінантність',
                    'kind': 'number',
                    'min': 0,
                    'max': 1,
                    'step': 0.05},
 'game.saturation': {'group': 'Gaming',
                     'label': 'Насиченість',
                     'kind': 'number',
                     'min': 0,
                     'max': 2,
                     'step': 0.05},
 'game.ema': {'group': 'Gaming', 'label': 'EMA', 'kind': 'number', 'min': 0.01, 'max': 1, 'step': 0.01},
 'game.max_brightness': {'group': 'Gaming',
                         'label': 'Ліміт яскравості, %',
                         'kind': 'number',
                         'min': 1,
                         'max': 100,
                         'step': 1},
 'game.transition_ms': {'group': 'Gaming',
                        'label': 'Перехід, мс',
                        'kind': 'number',
                        'min': 30,
                        'max': 2000,
                        'step': 1},
 'game.fast_alpha': {'group': 'Gaming',
                     'label': 'Швидкий EMA',
                     'kind': 'number',
                     'min': 0.01,
                     'max': 1,
                     'step': 0.01},
 'game.scene_alpha': {'group': 'Gaming',
                      'label': 'EMA зміни сцени',
                      'kind': 'number',
                      'min': 0.01,
                      'max': 1,
                      'step': 0.01},
 'game.scene_transition_ms': {'group': 'Gaming',
                              'label': 'Перехід сцени, мс',
                              'kind': 'number',
                              'min': 30,
                              'max': 2000,
                              'step': 1},
 'music.algorithm': {'group': 'Music',
                     'label': 'Алгоритм',
                     'kind': 'choice',
                     'options': ['CINEMATIC', 'LEGACY']},
 'music.dominance': {'group': 'Music',
                     'label': 'Домінантність',
                     'kind': 'number',
                     'min': 0,
                     'max': 1,
                     'step': 0.05},
 'music.saturation': {'group': 'Music',
                      'label': 'Насиченість',
                      'kind': 'number',
                      'min': 0,
                      'max': 2,
                      'step': 0.05},
 'music.ema': {'group': 'Music', 'label': 'EMA', 'kind': 'number', 'min': 0.01, 'max': 1, 'step': 0.01},
 'music.max_brightness': {'group': 'Music',
                          'label': 'Ліміт яскравості, %',
                          'kind': 'number',
                          'min': 1,
                          'max': 100,
                          'step': 1},
 'music.transition_ms': {'group': 'Music',
                         'label': 'Перехід, мс',
                         'kind': 'number',
                         'min': 30,
                         'max': 2000,
                         'step': 1},
 'music.fast_alpha': {'group': 'Music',
                      'label': 'Швидкий EMA',
                      'kind': 'number',
                      'min': 0.01,
                      'max': 1,
                      'step': 0.01},
 'music.scene_alpha': {'group': 'Music',
                       'label': 'EMA зміни сцени',
                       'kind': 'number',
                       'min': 0.01,
                       'max': 1,
                       'step': 0.01},
 'music.scene_transition_ms': {'group': 'Music',
                               'label': 'Перехід сцени, мс',
                               'kind': 'number',
                               'min': 30,
                               'max': 2000,
                               'step': 1}}
DEFAULTS = {'COLOR_ALGORITHM': 'CINEMATIC',
 'SATURATION_BOOST': 1.1,
 'HUE_SHIFT': 0,
 'CINEMATIC_DOMINANCE': 0.65,
 'EMA_ALPHA': 0.8,
 'COLOR_TRANSITION_MS': 30,
 'CHANGE_THRESHOLD': 3,
 'ADAPTIVE_COLOR_SMOOTHING': True,
 'ADAPTIVE_COLOR_LOW_DELTA': 12.0,
 'ADAPTIVE_COLOR_HIGH_DELTA': 85.0,
 'ADAPTIVE_COLOR_SLOW_FACTOR': 0.2,
 'ADAPTIVE_COLOR_FAST_ALPHA': 0.98,
 'ADAPTIVE_BRIGHTNESS_ENABLED': True,
 'YEELIGHT_BRIGHTNESS_MIN': 1,
 'YEELIGHT_BRIGHTNESS_MAX': 100,
 'SCREEN_BRIGHTNESS_INPUT_MIN': 12.0,
 'SCREEN_BRIGHTNESS_INPUT_MAX': 150.0,
 'BRIGHTNESS_EMA_ALPHA': 0.75,
 'BRIGHTNESS_EMA_FALL': 0.35,
 'BRIGHTNESS_CHANGE_THRESHOLD': 1,
 'BRIGHTNESS_TRANSITION_MS': 30,
 'SMART_DARK_MODE': True,
 'DARK_BRIGHTNESS_THRESHOLD': 8,
 'BRIGHTNESS_RESTORE_THRESHOLD': 12,
 'DARK_HOLD_SECONDS': 0.6,
 'SMART_DARK_POWER_OFF_SECONDS': 0.3,
 'SMART_DARK_RESTORE_SECONDS': 0.25,
 'SCENE_CHANGE_DETECTION': True,
 'SCENE_CHANGE_PIXEL_DELTA': 42,
 'SCENE_CHANGE_MIN_MEAN_DELTA': 25.0,
 'SCENE_CHANGE_MIN_CHANGED_RATIO': 0.38,
 'SCENE_CHANGE_COOLDOWN_SECONDS': 0.25,
 'SCENE_CHANGE_COLOR_ALPHA': 0.98,
 'SCENE_CHANGE_TRANSITION_MS': 30,
 'AUTO_HUE_PROFILES': True,
 'PROCESS_FPS': 30,
 'CAMERA_COLOR_CALIBRATION': False,
 'YEELIGHT_BLUE_PROTECTION': False,
 'CROP_X': 20,
 'CROP_Y': 60,
 'CROP_WIDTH': 408,
 'CROP_HEIGHT': 95,
 'video.algorithm': 'CINEMATIC',
 'video.dominance': 0.55,
 'video.saturation': 1.1,
 'video.ema': 0.25,
 'video.max_brightness': 100,
 'video.transition_ms': 220,
 'video.fast_alpha': 0.45,
 'video.scene_alpha': 0.55,
 'video.scene_transition_ms': 150,
 'game.algorithm': 'CINEMATIC',
 'game.dominance': 0.75,
 'game.saturation': 1.25,
 'game.ema': 0.98,
 'game.max_brightness': 100,
 'game.transition_ms': 30,
 'game.fast_alpha': 1.0,
 'game.scene_alpha': 1.0,
 'game.scene_transition_ms': 30,
 'music.algorithm': 'CINEMATIC',
 'music.dominance': 0.65,
 'music.saturation': 1.15,
 'music.ema': 0.55,
 'music.max_brightness': 100,
 'music.transition_ms': 120,
 'music.fast_alpha': 0.9,
 'music.scene_alpha': 0.9,
 'music.scene_transition_ms': 60}

def validate(values):
    if not isinstance(values, dict) or set(values) != set(SCHEMA):
        raise ValueError('Settings keys do not match schema')
    result = {}
    for key, rule in SCHEMA.items():
        value = values[key]
        kind = rule['kind']
        if kind == 'bool':
            ok = type(value) is bool
        elif kind == 'choice':
            ok = isinstance(value, str) and value in rule['options']
        else:
            ok = (type(value) in (int, float) and rule['min'] <= value <= rule['max'])
            if ok and rule['step'] == 1:
                ok = value == int(value)
                if ok:
                    value = int(value)
        if not ok:
            raise ValueError('Invalid value: ' + key)
        result[key] = value
    v = result
    for low, high in [('ADAPTIVE_COLOR_LOW_DELTA','ADAPTIVE_COLOR_HIGH_DELTA'),
                      ('SCREEN_BRIGHTNESS_INPUT_MIN','SCREEN_BRIGHTNESS_INPUT_MAX'),
                      ('DARK_BRIGHTNESS_THRESHOLD','BRIGHTNESS_RESTORE_THRESHOLD')]:
        if v[low] >= v[high]:
            raise ValueError(low + ' must be below ' + high)
    if v['YEELIGHT_BRIGHTNESS_MIN'] > v['YEELIGHT_BRIGHTNESS_MAX']:
        raise ValueError('Minimum brightness exceeds maximum')
    for mode in ('video','game','music'):
        if v[mode+'.max_brightness'] < v['YEELIGHT_BRIGHTNESS_MIN']:
            raise ValueError(mode + ': profile maximum below global minimum')
    if v['CROP_X']+v['CROP_WIDTH'] > 1280 or v['CROP_Y']+v['CROP_HEIGHT'] > 720:
        raise ValueError('Crop must fit the 1280 x 720 stream')
    return result


def migrate_color_settings(values):
    if not isinstance(values, dict):
        return values

    added = {
        'CAMERA_COLOR_CALIBRATION',
        'YEELIGHT_BLUE_PROTECTION'
    }

    if set(values) == set(SCHEMA) - added:
        values = values.copy()
        for key in added:
            values[key] = DEFAULTS[key]

    return values


def load(path=None):
    path = PATH if path is None else Path(path)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {'revision': 0, 'current': copy.deepcopy(DEFAULTS), 'previous': None}
    with os.fdopen(fd, 'r', encoding='utf-8') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_size > 32768:
            raise ValueError('Settings file must be a private regular file owned by the application user')
        data = json.loads(f.read(32769))
    if not isinstance(data, dict) or set(data) != {'revision','current','previous'} or type(data['revision']) is not int or data['revision'] < 1:
        raise ValueError('Invalid settings document')
    data['current'] = validate(migrate_color_settings(data['current']))
    if data['previous'] is not None:
        data['previous'] = validate(migrate_color_settings(data['previous']))
    return data


def save(action, revision, values=None, path=None):
    # Caller serializes concurrent requests; revision prevents stale-tab overwrites.
    path = PATH if path is None else Path(path)
    old = load(path)
    if type(revision) is not int or revision != old['revision']:
        raise ValueError('Settings changed; reload before saving')
    if action == 'save':
        current = validate(values)
    elif action == 'reset':
        current = validate(DEFAULTS)
    elif action == 'rollback' and old['previous'] is not None:
        current = old['previous']
    else:
        raise ValueError('No previous settings or unknown action')
    new = {'revision': old['revision']+1, 'current': current, 'previous': old['current']}
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = path.parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError('Settings directory must be private and owned by the application user')
    fd, temp = tempfile.mkstemp(prefix='.settings-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(new, f, allow_nan=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    return new
