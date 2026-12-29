conf = configuration_data()
conf.set('PYTHON', python.find_installation('python3').full_path())
conf.set('VERSION', meson.project_version())
conf.set('pkgdatadir', pkgdatadir)

configure_file(
  input: 'hafenkino.in',
  output: 'hafenkino',
  configuration: conf,
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

install_data(
  'hafenkino/__init__.py',
  'hafenkino/__main__.py',
  'hafenkino/boats.py',
  'hafenkino/controls.py',
  'hafenkino/draw.py',
  'hafenkino/i18n.py',
  'hafenkino/main.py',
  'hafenkino/mapview.py',
  'hafenkino/scenarios.py',
  'hafenkino/settings.py',
  'hafenkino/setup.py',
  'hafenkino/sim.py',
  'hafenkino/simpage.py',
  'hafenkino/sound.py',
  'hafenkino/window.py',
  install_dir: pkgdatadir / 'hafenkino',
)
