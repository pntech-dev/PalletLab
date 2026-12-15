# План удаления старого клиента и прототипов

Список согласован пользователем и удалён 15.12.2026. Сохранены история Git,
проекты пользователя и локальные тестовые данные, в том числе неотслеживаемый
кэш в `test_scripts/`. Ниже сохранён состав удаления для проверки и истории.

## Старый Qt-клиент

Эти файлы относятся к прежнему окну или к его PyVista-просмотрщику. Текущий
веб-клиент использует `src/web_main.py`, React и Three.js. Отдельный Qt-
обновлятор, CAD-импортёры и общие контроллеры в список удаления не входят.

- `src/main.py`
- `src/palletlab/ui/main_window.py`
- `src/palletlab/ui/input_panel.py`
- `src/palletlab/ui/layer_cards.py`
- `src/palletlab/ui/resources.qrc`
- `src/palletlab/ui/resources_rc.py`
- `src/palletlab/ui/tool_state.py`
- `src/palletlab/ui/update_dialog.py` — старое окно проверки обновлений;
  отдельный установщик обновлений `src/updater_main.py` сохраняется.
- `src/palletlab/visualization/__init__.py`
- `src/palletlab/visualization/pallet_view.py`

## Ресурсы старого окна

Ресурс обновлятора `src/palletlab/ui/assets/update-close.svg` сохраняется.
Удалённые файлы:

- `src/palletlab/ui/assets/brand/logo.svg`
- `src/palletlab/ui/assets/check.svg`
- `src/palletlab/ui/assets/chevron-down.svg`
- `src/palletlab/ui/assets/chevron-up.svg`
- `src/palletlab/ui/assets/radio-checked.svg`
- `src/palletlab/ui/assets/radio-unchecked.svg`
- `src/palletlab/ui/assets/illustrations/material-beam.svg`
- `src/palletlab/ui/assets/icons/check.svg`
- `src/palletlab/ui/assets/icons/chevron-down.svg`
- `src/palletlab/ui/assets/icons/chevron-up.svg`
- `src/palletlab/ui/assets/icons/cross.svg`
- `src/palletlab/ui/assets/icons/info.svg`
- `src/palletlab/ui/assets/icons/inscribe.svg`
- `src/palletlab/ui/assets/icons/maximize-2.svg`
- `src/palletlab/ui/assets/icons/minimize-2.svg`
- `src/palletlab/ui/assets/icons/minus.svg`
- `src/palletlab/ui/assets/icons/mouse-left.svg`
- `src/palletlab/ui/assets/icons/mouse-right.svg`
- `src/palletlab/ui/assets/icons/mouse.svg`
- `src/palletlab/ui/assets/icons/plus.svg`
- `src/palletlab/ui/assets/icons/size-X.svg`
- `src/palletlab/ui/assets/icons/size-Z.svg`
- `src/palletlab/ui/assets/icons/size-y.svg`
- `src/palletlab/ui/assets/icons/size.svg`
- `src/palletlab/ui/assets/icons/trash.svg`
- `src/palletlab/ui/assets/icons/warning.svg`

## Тесты старого клиента

- `tests/test_main_window_logic.py`
- `tests/test_pallet_view_registry.py`
- `tests/test_tool_state.py`
- `tests/test_update_dialog.py`

Из `tests/test_main.py` удалён только тест запуска старого
`src/main.py`, из `tests/test_calculator.py` — только тест отрисовки размеров
старым `PalletView`. Остальные тесты расчётов, импорта, экспорта и веб-API
остаются. Удалены тесты прежней реализации; для веб-версии добавлена проверка
накопительных размеров и отсутствия обязательной зависимости от Qt.

## Прототипы и диагностика

Эти отслеживаемые файлы не вызываются приложением или CI; диагностический
скрипт привязан к конкретному локальному кэшу и установленному Edge:

- `frontend/diagnostic-browser.mjs`
- `frontend/diagnostic-fixture.json`
- `frontend/diagnostic.html`
- `frontend/src/diagnostic.tsx`
- `test_scripts/kompas_pallet_generator_v2.py`
- `test_scripts/solidworks_test.py`
- `test_scripts/step_support_detector.py`

Это исследовательские прототипы CAD. Их код останется доступен в истории Git,
но после удаления они перестанут быть частью рабочего дерева проекта.

## Зависимости и проверки

`pyvistaqt` исключён из `requirements.txt`. Сохранены `PyQt5` для обновлятора,
`pyvista` для импортёров моделей, контроллер и геометрия viewport для веб-сервиса.
Контроллер получает таймер от вызывающей стороны и не импортирует Qt.

Проверка 15.12.2026: `pyvistaqt` и `QtPy` удалены из виртуального окружения,
`pip check` не обнаружил нарушенных зависимостей. После удаления прошли 475
Python-тестов, 83 frontend-теста, сборка frontend, Ruff и mypy. Встроенный
smoke-тест веб-приложения дополнительно выполнен с заблокированным импортом
PyQt5 и pyvistaqt. Собранные приложение и обновлятор проверены изолированным
запуском; portable/update-архивы прошли проверку состава и контрольной суммы,
а упакованный STEP-процесс обработал тестовую модель. Старые Qt-модули,
QtPy и pyvistaqt отсутствуют в архиве основного исполняемого файла.
Полноценный CAD-сценарий после очистки и новый пользовательский прогон
установщика этими проверками не заменяются.

После очистки собраны штатный Setup в
`build/codex-remove-qt-no-legacy/final/` и тестовый Setup с локальным
обновлением до 9.9.9 в соседнем `manual-update/`. Целостность тестового ZIP,
актуальность frontend, наличие ресурса обновлятора и отсутствие `.pdb`
проверены; новые Setup-файлы ожидают пользовательской проверки.
