# parent-password-login — qo'llash

Asos: `deploy/2026-10-11` @ `43cf06b` (production ref). `abu` branchida OTP/review/delete-account kodi yo'q,
shuning uchun bu fayllarni `abu` ustiga **ko'chirmang**.

Bu katalogdagi fayllar 43cf06b dagi fayllarning to'liq, o'zgartirilgan nusxalari (yo'llar repo ildiziga nisbatan):

```
backend/security.py                      # parol siyosati, generator, pwv claim
backend/parent/deps.py                   # pwv tekshiruvi (parol o'zgarsa access token darhol 401)
backend/parent/schemas.py                # ParentChangePasswordRequest
backend/parent/router_parent.py          # POST /parent/auth/change-password, login tuzatishlari
backend/parent/phone_auth/service.py     # review raqami ↔ statik kod ajratildi
backend/main.py                          # admin create/reset: 20 belgi, telefon normallash, audit, no-store
backend/schemas.py                       # admin parol validatori (≥15 belgi, ≤72 bayt)
backend/tests/test_parent_password.py    # YANGI testlar
frontend/src/components/Parents.jsx      # CRM forma: 15 belgi
docs/parent-api/password-login.md        # YANGI: shartnoma, admin reset, review migratsiyasi, rollout
docs/parent-api/README.md, openapi.yaml  # change-password
```

```bash
cd /var/www/it-hub
git worktree add -b feat/parent-password-login ../it-hub-ppl deploy/2026-10-11
cp -r patches/parent-password-login/backend patches/parent-password-login/frontend \
      patches/parent-password-login/docs ../it-hub-ppl/
cd ../it-hub-ppl
git diff --stat                      # faqat yuqoridagi 12 fayl bo'lishi kerak
/var/www/it-hub/.venv/bin/python -m pytest backend/tests/test_parent_password.py \
    backend/tests/test_parent.py backend/tests/test_phone_auth.py backend/tests/test_academic.py -q
/var/www/it-hub/.venv/bin/python -m pytest backend/tests -q      # to'liq to'plam
```

Testlar conftest orqali vaqtinchalik SQLite bazada ishlaydi (`.env` dagi DATABASE_URL ishlatilmaydi), Telegram
Gateway chaqirilmaydi.
