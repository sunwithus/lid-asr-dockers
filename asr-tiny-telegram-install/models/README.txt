Модели Telegram (tinyasr + tinylid), каталог монтируется в /models (ro)
=====================================================================

ASR (tinyasr, формат 9, без сжатия)
  uz.tzf            39 151 265 байт — en, uz-Latn, uz-Latin-Russian, uz-Cyrl
  en-ru-uk.tzf      38 257 705 байт — en, ru, uk

LID (tinylid)
  tinylid.bin        4 443 098 байт — 78 языков + other (актуальная, tinyasr main)
  tinylid-59-v15.bin 4 438 743 байт — 59 языков + other (LifeAi-dev/tinyasr, v15)

Источники
  https://huggingface.co/LifeAi-dev/tinyasr/resolve/main/uz.tzf
  https://huggingface.co/LifeAi-dev/tinyasr/resolve/main/en-ru-uk.tzf
  https://huggingface.co/LifeAi-dev/tinyasr/resolve/main/tinylid.bin
  https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/tinylid.bin.gz  (gzip)

Лицензия: GPL-3.0-or-later.

SHA256
  uz.tzf             1D792A998E99F902E9FB5222EFCBF9C0672BCD933F7B547F796DC5E29586058A
  en-ru-uk.tzf       78AB8BFDF294829DCC804EC9403283BB9CE4E69483EA59812C49EA5934B7EE69
  tinylid.bin        FD4535843D26625A3267B5CA269E145007C62188DA718672930BB409653E64BC
  tinylid-59-v15.bin 866DCBC28E0C02DF2EF06BED564D0B94CCB7C680BAA835FCC3F06AB01E7C123B

Проверка целостности (PowerShell):
  Get-ChildItem *.tzf,*.bin | Get-FileHash -Algorithm SHA256
