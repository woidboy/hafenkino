project('hafenkino',
  version: '0.2.1',
  meson_version: '>= 1.0.0',
  license: 'GPL-3.0-or-later',
)

python = import('python')
gnome = import('gnome')

app_id = 'io.github.woidboy.Hafenkino'
pkgdatadir = get_option('prefix') / get_option('datadir') / meson.project_name()

subdir('data')
subdir('src')

test('Physics', python.find_installation('python3'),
  args: ['-m', 'unittest', 'discover', 'tests'],
  workdir: meson.project_source_root(),
  timeout: 600,
)

gnome.post_install(
  gtk_update_icon_cache: true,
  update_desktop_database: true,
)
