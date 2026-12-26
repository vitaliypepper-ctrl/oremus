# Утреня — Літургія годин РКЦ (автооновлення на GitHub Pages)

Персональна мобільна сторінка для щоденної молитви Утренею з вбудованою Годиною читань (річний та дворічний цикли в перекладі о. Івана Хоменка), Євангелієм дня, перекладеним коментарем із `vangelodelgiorno.org` та таймером Ісусової молитви.

## Швидкий запуск
1. Завантажте всі файли з цього архіву у ваш репозиторій на GitHub (наприклад, `utrenya`).
2. Отримайте безкоштовний API-ключ у Google AI Studio (`https://aistudio.google.com/apikey`).
3. У репозиторії відкрийте **Settings → Secrets and variables → Actions → New repository secret**:
   - Name: `GEMINI_API_KEY`
   - Secret: ваш ключ.
4. Увімкніть сайт у **Settings → Pages**:
   - Source: `Deploy from a branch`
   - Branch: `main` / `/ (root)` → **Save**.
5. Запустіть перше оновлення вручну: вкладка **Actions → Щоденне оновлення Утрені → Run workflow**.
