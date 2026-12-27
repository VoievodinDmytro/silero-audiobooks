# Домашний сервер

Компьютер с Linux по одной озвучивает все книги из `library/`, а OpenReader на нём показывает их с подсветкой слов. Проверено на Fedora 44, старый ноутбук с i5-4258U и 4 ГБ памяти: примерно в 9 раз быстрее чтения вслух.

*Voices a whole library in the background on a small Linux machine and serves it with OpenReader.*

## Установка

Нужны Docker с Compose, Python 3.10 или новее, systemd, curl и openssl, около 6 ГБ на программы и место под звук (примерно 100 МБ на час).

```bash
git clone https://github.com/VoievodinDmytro/silero-audiobooks ~/audiobooks
bash ~/audiobooks/server/setup.sh
```

Положи книги EPUB в `~/audiobooks/library`. FB2 сначала добавь в программу на Windows: готовые EPUB появятся в её папке `ready`.

## Как пользоваться

- Адрес на самом сервере: `http://127.0.0.1:3003`. Логин и пароль: `~/audiobooks/server/.env`.
- Что готово: `cd ~/audiobooks && .venv/bin/python server/night.py status`
- Есть ли время слов: `.venv/bin/python server/words.py часть-названия`
- Таймер сна: луна рядом со скоростью в проигрывателе, от 5 до 90 минут. Её добавляет `openreader_timer.py` при установке, только для OpenReader 5.7.2.
- Список книг виден сразу целиком (до 200, без «Load more»), а прошлая копия списка показывается, пока грузится свежая: `openreader_shelf.py`.
- Остановить: `systemctl --user disable --now audiobooks-queue`
- Порядок: сначала короткие книги. Чтобы поставить книгу вперёд, создай `order.json`: `{"Название файла без .epub": 1}`.

## Не мешает остальному

У голоса и очереди самый низкий приоритет и жёсткие лимиты памяти и процессора. Очередь сама останавливается и освобождает память, если включён рабочий стол GNOME или KDE, компьютер работает от батареи, процессор горячее 88°, памяти меньше 450 МБ или диска меньше 15 ГБ. Потом продолжает с того же места.

## С телефона

Всё слушает только `127.0.0.1`. Через [Tailscale](https://tailscale.com) сервер увидят только твои устройства:

```bash
sudo bash ~/audiobooks/server/tailnet.sh
bash ~/audiobooks/server/address.sh https://ИМЯ.ts.net:3443 https://ИМЯ.ts.net:3444
```

Имя покажет первая команда. На телефоне включи Tailscale и открой первый адрес. Не открывай сервер всему интернету: регистрация в OpenReader не закрыта, а книги защищены авторским правом.
