# Сырые данные (в git не попадают, см. .gitignore)

Нужны только для калибровки генератора (`ml/calibrate_rfsd.py`, `calibrate_fns.py`, `calibrate_sba.py` -> `ml/calibration/*.json`).
В продукт попадают только синтетические данные. Наборы, использованные в калибровке, перечислены в THIRD_PARTY_NOTICES.md;
остальные скачивались для изучения предметной области.

## Россия
| Папка | Источник | Лицензия |
|---|---|---|
| rfsd/ | RFSD, https://huggingface.co/datasets/irlspbru/RFSD, parquet по годам 2019-2025 | CC BY 4.0 |
| fns/debtam.zip | ФНС: недоимка и задолженность по пеням/штрафам (nalog.gov.ru/opendata) | открытые данные |
| fns/revexp.zip | ФНС: суммы доходов и расходов по бухотчётности | открытые данные |
| fns/paytax.zip | ФНС: сведения об уплаченных налогах | открытые данные |
| fns/taxoffence.zip | ФНС: налоговые правонарушения и штрафы | открытые данные |
| fns/rsmp.zip | ФНС: реестр МСП на 10.10.2026 (7594 XML, 21 ГБ после распаковки; содержит ФИО реальных ИП, использовать только для агрегатов) | открытые данные |
| kaggle/survival-rate-of-russian-companies | jocelyndumlao/survival-rate-of-russian-companies | см. страницу |
| kaggle/rus-stocks-funds | redeugene/rus-stocks-funds (мультипликаторы MOEX) | см. страницу |
| kaggle/data-from-investor-crowdlending-platform | nikitabelousov1/... | см. страницу |

## Зарубежные, с разметкой дефолта/банкротства
| Папка | Источник | Лицензия |
|---|---|---|
| sba/ | SBA «Should This Loan be Approved or Denied?» (полный CSV, 899k строк) | CC0 |
| polish_bankruptcy/ | UCI Polish Companies Bankruptcy Data | CC BY 4.0 |
| kaggle/company-bankruptcy-prediction | fedesoriano (Тайвань) | см. страницу |
| kaggle/american-companies-bankruptcy-prediction-dataset | utkarshx27 | см. страницу |
| kaggle/financial-distress | shebrahimi | см. страницу |
| kaggle/corporate-credit-rating, corporate-credit-rating-with-financial-ratios | рейтинги корпораций | см. страницу |
| kaggle/credit-and-smes-synth-data-credit-analysis | youssefismail20 | см. страницу |
| kaggle/credit-risk-dataset-50k-loans-10-sectors | sergionefedov | см. страницу |
| kaggle/give-me-some-credit-dataset | Give Me Some Credit | см. страницу |
| kaggle/zindi-financial-health-data-prediction-challenge | SME financial health | см. страницу |
