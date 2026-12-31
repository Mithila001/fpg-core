import asyncio
import json
from types import SimpleNamespace

from experiments.t_series.t04a import monitor


class Element:
    def __init__(self, ui, kind, text='', value=None, options=None, on_click=None):
        self.ui, self.kind, self.text = ui, kind, text
        self._value, self.options, self.on_click_handler = value, options, on_click
        self.change_handler = None
        self.enabled = True
        self.options_data = None
        if kind == 'echart':
            self.options = options
            self.updates = 0
        ui.elements.append(self)

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, value):
        changed = value != self._value
        self._value = value
        if changed and self.change_handler:
            self.change_handler(SimpleNamespace(value=value))

    def classes(self, *_): return self
    def props(self, *_): return self
    def style(self, *_): return self
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def enable(self): pass
    def set_enabled(self, value): self.enabled = value
    def set_text(self, value): self.text = value
    def set_options(self, value): self.options = value
    def on_click(self, callback): self.on_click_handler = callback
    def on_value_change(self, callback): self.change_handler = callback
    def clear(self): pass
    def update(self): self.updates += 1


class FakeUI:
    def __init__(self):
        self.elements = []
        self.context = SimpleNamespace(client=SimpleNamespace(connected=self.connected))
    async def connected(self): pass
    def dark_mode(self): return Element(self, 'dark')
    def select(self, options, value=None, **_): return Element(self, 'select', value=value, options=options)
    def label(self, text=''): return Element(self, 'label', text=text)
    def button(self, text='', on_click=None, **_): return Element(self, 'button', text=text, on_click=on_click)
    def checkbox(self, text, value=False): return Element(self, 'checkbox', text=text, value=value)
    def echart(self, options): return Element(self, 'echart', options=options)
    def row(self): return Element(self, 'row')
    def column(self): return Element(self, 'column')
    def expansion(self, text, **_): return Element(self, 'expansion', text=text)
    def timer(self, _seconds, callback):
        self.tick = callback
        return SimpleNamespace()


class FakeCanvas:
    instance = None
    def __init__(self):
        self.shows = []
        FakeCanvas.instance = self
    def show(self, *args, **kwargs): self.shows.append((args, kwargs))
    def camera(self, _action): pass


def test_monitor_discovers_and_refreshes_selected_candidate(monkeypatch, tmp_path):
    ui = FakeUI()
    monkeypatch.setattr(monitor, 'ui', ui)
    monkeypatch.setattr(monitor, 'shell', lambda *a, **k: None)
    monkeypatch.setattr(monitor, 'FloorPlanCanvas', FakeCanvas)
    monkeypatch.setattr(monitor, 'PathFromEnv', lambda: tmp_path)
    asyncio.run(monitor.monitor_view())
    selector = next(e for e in ui.elements if e.kind == 'select')
    assert selector.value is None
    assert any('Waiting' in e.text for e in ui.elements if e.kind == 'label')

    def write(name, status, evaluations):
        directory = tmp_path / name
        directory.mkdir(exist_ok=True)
        (directory / 'experiment.json').write_text(json.dumps({
            'experiment_id': name, 'status': status, 'evaluations': evaluations,
            'execution_configuration': {'target_quality_score': 80},
        }), encoding='utf-8')

    pending = {'evaluation_sequence': 1, 'outcome': 'pending'}
    write('historical', 'completed', [pending])
    ui.tick()
    assert selector.value == 'historical'
    write('active', 'active', [pending, {'evaluation_sequence': 2, 'outcome': 'pending'}])
    ui.tick()
    assert selector.value == 'historical'
    selector.value = 'active'
    previous = next(e for e in ui.elements if e.kind == 'button' and e.text == 'Previous')
    previous.on_click_handler()
    assert any('Evaluation 1 / 2' == e.text for e in ui.elements if e.kind == 'label')
    shows = len(FakeCanvas.instance.shows)
    pending.update(outcome='completed', validity='valid', quality_score_available=True, quality_score=75)
    write('active', 'active', [pending, {'evaluation_sequence': 2, 'outcome': 'pending'}])
    ui.tick()
    assert any('Evaluation 1 / 2' == e.text for e in ui.elements if e.kind == 'label')
    assert any('75' in e.text for e in ui.elements if e.kind == 'label')
    assert len(FakeCanvas.instance.shows) == shows
    chart = next(e for e in ui.elements if e.kind == 'echart')
    assert chart.options['series'][0]['data'] == [75, None]
    assert chart.options['series'][2]['data'] == [80, 80]
    updates = chart.updates
    ui.tick()
    assert chart.updates == updates
