// Данные для мока: каталог продуктов и 12 синтетических компаний.
// Записаны с настоящего бэка API v0.4 (GET /products, GET /demo/clients, карточки сотрудника и решения
// по типовой заявке каждой компании), поэтому мок отвечает так же, как бэк.

export const PRODUCTS = [
  {
    "id": "OVD",
    "name": "Овердрафт",
    "min_amount": "100000.00",
    "max_amount": "5000000.00",
    "min_term_months": 12,
    "max_term_months": 12,
    "rate_from": 21.0,
    "rate_to": 26.0,
    "min_business_age_months": 6,
    "min_annual_revenue": "3000000.00",
    "collateral": "нет"
  },
  {
    "id": "OBOR",
    "name": "Кредит на пополнение оборотных средств",
    "min_amount": "300000.00",
    "max_amount": "30000000.00",
    "min_term_months": 6,
    "max_term_months": 36,
    "rate_from": 19.0,
    "rate_to": 26.0,
    "min_business_age_months": 12,
    "min_annual_revenue": "5000000.00",
    "collateral": "по решению"
  },
  {
    "id": "INV",
    "name": "Инвестиционный кредит",
    "min_amount": "500000.00",
    "max_amount": "100000000.00",
    "min_term_months": 12,
    "max_term_months": 84,
    "rate_from": 17.0,
    "rate_to": 23.0,
    "min_business_age_months": 12,
    "min_annual_revenue": "8000000.00",
    "collateral": "по решению"
  },
  {
    "id": "EXP",
    "name": "Экспресс-кредит без залога",
    "min_amount": "50000.00",
    "max_amount": "3000000.00",
    "min_term_months": 3,
    "max_term_months": 24,
    "rate_from": 24.0,
    "rate_to": 32.0,
    "min_business_age_months": 3,
    "min_annual_revenue": "1000000.00",
    "collateral": "нет"
  }
];

export const PERSONAS = [
  {
    "login": "demo01@alfa-demo.test",
    "monthly_revenue": 15750000,
    "bki_monthly_payment": 420000,
    "key": "ideal",
    "title": "Идеальный клиент -> одобрение",
    "name": "ООО «Ромашка Логистик»",
    "inn": "1699900019",
    "product_id": "OBOR",
    "amount": "10000000.00",
    "term_months": 24,
    "purpose": "пополнение оборотных средств",
    "type": "OOO",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2018-04-20",
        "okved": "49.11",
        "region": "Республика Татарстан",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "180000000.00",
        "tax_debt": "0.00",
        "employees": 20
      },
      "bki": {
        "active_loans": 1,
        "overdue_days_max": 0,
        "requests_30d": 0
      }
    },
    "scoring": {
      "score": 648,
      "pd": 0.00377,
      "grade": "A",
      "grade_name": "минимальный риск",
      "reasons": [],
      "points": {
        "account_margin": {
          "points": 49,
          "bin": "(4%; 9%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 26,
          "bin": "≤ 0.2",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 24,
          "bin": "нет",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 19,
          "bin": "(5.6; 11]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 20,
          "bin": "(0.05; 0.094]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 27,
          "bin": "> 66 млн ₽",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 27,
          "bin": "(22%; 56%]",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 7,
          "bin": "нет",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "approved",
    "reasons": [
      "Запрошенные условия соответствуют правилам демо"
    ],
    "next_steps": "Примите условия, чтобы перейти к подписанию",
    "offer_ratio": 1.0
  },
  {
    "login": "demo02@alfa-demo.test",
    "monthly_revenue": 1050000,
    "bki_monthly_payment": 45000,
    "key": "greedy",
    "title": "Просит слишком много -> контрпредложение",
    "name": "ИП Петров Алексей Викторович",
    "inn": "669990000239",
    "product_id": "OBOR",
    "amount": "15000000.00",
    "term_months": 12,
    "purpose": "закупка товара и сырья",
    "type": "IP",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2023-08-08",
        "okved": "47.11",
        "region": "Свердловская область",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "12000000.00",
        "tax_debt": "0.00",
        "employees": 3
      },
      "bki": {
        "active_loans": 1,
        "overdue_days_max": 0,
        "requests_30d": 0
      }
    },
    "scoring": {
      "score": 605,
      "pd": 0.01654,
      "grade": "C",
      "grade_name": "умеренно низкий",
      "reasons": [
        {
          "feature": "pti",
          "text": "Высокая нагрузка платежами относительно оборота",
          "detail": "Платежи по кредитам (с новым) / месячный оборот: > 1.3",
          "points_below_avg": 12.8
        },
        {
          "feature": "business_age_years",
          "text": "Небольшой срок работы бизнеса",
          "detail": "Возраст бизнеса, лет: (1.3; 5.6]",
          "points_below_avg": 8.4
        }
      ],
      "points": {
        "account_margin": {
          "points": 49,
          "bin": "(4%; 9%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 26,
          "bin": "≤ 0.2",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 24,
          "bin": "нет",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 11,
          "bin": "(1.3; 5.6]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 0,
          "bin": "> 1.3",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 20,
          "bin": "(8.9 млн ₽; 66 млн ₽]",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 19,
          "bin": "нет данных",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 7,
          "bin": "нет",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "counter_offer",
    "reasons": [
      "Запрошенный платёж превышает допустимую нагрузку; предлагаем меньшую сумму"
    ],
    "next_steps": "Проверьте новую сумму и примите предложение либо откажитесь",
    "offer_ratio": 0.266425
  },
  {
    "login": "demo03@alfa-demo.test",
    "monthly_revenue": 3937500,
    "bki_monthly_payment": 0,
    "key": "nodocs",
    "title": "Нет выписки -> запрос документов",
    "name": "ООО «Вектор Строй»",
    "inn": "5099900039",
    "product_id": "OBOR",
    "amount": "5000000.00",
    "term_months": 18,
    "purpose": "пополнение оборотных средств",
    "type": "OOO",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2022-10-19",
        "okved": "41.11",
        "region": "Московская область",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "45000000.00",
        "tax_debt": "0.00",
        "employees": 6
      },
      "bki": {
        "active_loans": 0,
        "overdue_days_max": 0,
        "requests_30d": 0
      }
    },
    "scoring": {
      "score": 609,
      "pd": 0.01443,
      "grade": "C",
      "grade_name": "умеренно низкий",
      "reasons": [
        {
          "feature": "business_age_years",
          "text": "Небольшой срок работы бизнеса",
          "detail": "Возраст бизнеса, лет: (1.3; 5.6]",
          "points_below_avg": 8.4
        }
      ],
      "points": {
        "account_margin": {
          "points": 49,
          "bin": "(4%; 9%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 10,
          "bin": "(0.3; 0.41]",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 24,
          "bin": "нет",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 11,
          "bin": "(1.3; 5.6]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 20,
          "bin": "(0.05; 0.094]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 20,
          "bin": "(8.9 млн ₽; 66 млн ₽]",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 19,
          "bin": "нет данных",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 7,
          "bin": "нет",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "info_requested",
    "reasons": [
      "Нужны дополнительные данные для рассмотрения заявки"
    ],
    "next_steps": "Дополните данные и отправьте их на повторную оценку",
    "info_request": {
      "message": "Дополните сведения о компании",
      "fields": [
        {
          "key": "has_bank_statement",
          "label": "Получить выписку за 12 месяцев из демо-данных",
          "type": "boolean",
          "required": true
        },
        {
          "key": "has_financial_statements",
          "label": "Получить бухгалтерскую отчётность из демо-данных",
          "type": "boolean",
          "required": true
        }
      ]
    },
    "after_info": {
      "outcome": "approved",
      "reasons": [
        "Запрошенные условия соответствуют правилам демо"
      ],
      "next_steps": "Примите условия, чтобы перейти к подписанию"
    }
  },
  {
    "login": "demo04@alfa-demo.test",
    "monthly_revenue": 5250000,
    "bki_monthly_payment": 620000,
    "key": "delinquent",
    "title": "Просрочки 90+ -> отказ",
    "name": "ООО «Гермес Трейд»",
    "inn": "7799900045",
    "product_id": "EXP",
    "amount": "3000000.00",
    "term_months": 12,
    "purpose": "срочные расходы",
    "type": "OOO",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2021-10-19",
        "okved": "46.11",
        "region": "Москва",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "60000000.00",
        "tax_debt": "650000.00",
        "employees": 9
      },
      "bki": {
        "active_loans": 3,
        "overdue_days_max": 140,
        "requests_30d": 3
      }
    },
    "scoring": {
      "score": 518,
      "pd": 0.25538,
      "grade": "G",
      "grade_name": "очень высокий",
      "reasons": [
        {
          "feature": "dpd30_count",
          "text": "Были просрочки по кредитам",
          "detail": "Просрочки 30+ дней (число случаев): да",
          "points_below_avg": 21.0
        },
        {
          "feature": "tax_debt_amount",
          "text": "Есть налоговая задолженность",
          "detail": "Налоговая недоимка: да",
          "points_below_avg": 15.1
        },
        {
          "feature": "turnover_cv",
          "text": "Нестабильные поступления на счёт",
          "detail": "Нестабильность оборотов (коэф. вариации): > 0.48",
          "points_below_avg": 12.2
        }
      ],
      "points": {
        "account_margin": {
          "points": 24,
          "bin": "(-3%; 2%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 0,
          "bin": "> 0.48",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 0,
          "bin": "да",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 0,
          "bin": "да",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 11,
          "bin": "(1.3; 5.6]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 14,
          "bin": "(0.094; 0.22]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 20,
          "bin": "(8.9 млн ₽; 66 млн ₽]",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 20,
          "bin": "(1%; 22%]",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 0,
          "bin": "да",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "rejected",
    "reasons": [
      "В кредитной истории есть текущая просрочка или просрочка 90 дней и более"
    ],
    "next_steps": "Вы можете посмотреть причины решения и условия других продуктов"
  },
  {
    "login": "demo05@alfa-demo.test",
    "monthly_revenue": 1925000,
    "bki_monthly_payment": 70000,
    "key": "liquidation",
    "title": "Ликвидируется -> стоп-фактор",
    "name": "ООО «Старт Ап»",
    "inn": "7899900056",
    "product_id": "EXP",
    "amount": "2000000.00",
    "term_months": 12,
    "purpose": "срочные расходы",
    "type": "OOO",
    "enrichment": {
      "egrul": {
        "status": "В процессе ликвидации",
        "registered_at": "2024-09-12",
        "okved": "62.11",
        "region": "Санкт-Петербург",
        "liquidation": true
      },
      "fns": {
        "revenue_last_year": "22000000.00",
        "tax_debt": "0.00",
        "employees": 3
      },
      "bki": {
        "active_loans": 1,
        "overdue_days_max": 0,
        "requests_30d": 0
      }
    },
    "scoring": {
      "score": 584,
      "pd": 0.03365,
      "grade": "D",
      "grade_name": "умеренный",
      "reasons": [
        {
          "feature": "business_age_years",
          "text": "Небольшой срок работы бизнеса",
          "detail": "Возраст бизнеса, лет: (1.3; 5.6]",
          "points_below_avg": 8.4
        },
        {
          "feature": "turnover_cv",
          "text": "Нестабильные поступления на счёт",
          "detail": "Нестабильность оборотов (коэф. вариации): (0.41; 0.48]",
          "points_below_avg": 8.2
        }
      ],
      "points": {
        "account_margin": {
          "points": 35,
          "bin": "(2%; 4%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 4,
          "bin": "(0.41; 0.48]",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 24,
          "bin": "нет",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 11,
          "bin": "(1.3; 5.6]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 14,
          "bin": "(0.094; 0.22]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 20,
          "bin": "(8.9 млн ₽; 66 млн ₽]",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 20,
          "bin": "(1%; 22%]",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 7,
          "bin": "нет",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "rejected",
    "reasons": [
      "Компания находится в процессе ликвидации"
    ],
    "next_steps": "Вы можете посмотреть причины решения и условия других продуктов"
  },
  {
    "login": "demo06@alfa-demo.test",
    "monthly_revenue": 367500,
    "bki_monthly_payment": 0,
    "key": "young_ip",
    "title": "Молодой ИП без КИ -> ручной разбор",
    "name": "ИП Иванова Мария Сергеевна",
    "inn": "239990000616",
    "product_id": "EXP",
    "amount": "1200000.00",
    "term_months": 12,
    "purpose": "реклама и маркетинг",
    "type": "IP",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2026-05-26",
        "okved": "56.11",
        "region": "Краснодарский край",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "4200000.00",
        "tax_debt": "0.00",
        "employees": 1
      },
      "bki": {
        "active_loans": 0,
        "overdue_days_max": 0,
        "requests_30d": 1
      }
    },
    "scoring": {
      "score": 575,
      "pd": 0.04541,
      "grade": "D",
      "grade_name": "умеренный",
      "reasons": [
        {
          "feature": "business_age_years",
          "text": "Небольшой срок работы бизнеса",
          "detail": "Возраст бизнеса, лет: ≤ 1.3",
          "points_below_avg": 19.4
        },
        {
          "feature": "inquiries_30d",
          "text": "Много обращений за кредитами за последний месяц",
          "detail": "Запросы КИ за 30 дней: да",
          "points_below_avg": 5.0
        },
        {
          "feature": "pti",
          "text": "Высокая нагрузка платежами относительно оборота",
          "detail": "Платежи по кредитам (с новым) / месячный оборот: (0.22; 0.62]",
          "points_below_avg": 3.8
        }
      ],
      "points": {
        "account_margin": {
          "points": 49,
          "bin": "(4%; 9%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 10,
          "bin": "(0.3; 0.41]",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 24,
          "bin": "нет",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 0,
          "bin": "≤ 1.3",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 9,
          "bin": "(0.22; 0.62]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 15,
          "bin": "(3.3 млн ₽; 8.9 млн ₽]",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 19,
          "bin": "нет данных",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 0,
          "bin": "да",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "manual_review",
    "reasons": [
      "Оценка риска или недостаточная кредитная история требуют проверки сотрудником"
    ],
    "next_steps": "Заявка ожидает проверки сотрудником"
  },
  {
    "login": "demo07@alfa-demo.test",
    "monthly_revenue": 6125000,
    "bki_monthly_payment": 260000,
    "key": "taxdebt",
    "title": "Налоговая задолженность -> условия / контрпредложение",
    "name": "ООО «Эталон Продукт»",
    "inn": "6199900073",
    "product_id": "OBOR",
    "amount": "8000000.00",
    "term_months": 24,
    "purpose": "закупка товара и сырья",
    "type": "OOO",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2020-10-19",
        "okved": "10.11",
        "region": "Ростовская область",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "70000000.00",
        "tax_debt": "410000.00",
        "employees": 10
      },
      "bki": {
        "active_loans": 2,
        "overdue_days_max": 35,
        "requests_30d": 0
      }
    },
    "scoring": {
      "score": 604,
      "pd": 0.01711,
      "grade": "C",
      "grade_name": "умеренно низкий",
      "reasons": [
        {
          "feature": "dpd30_count",
          "text": "Были просрочки по кредитам",
          "detail": "Просрочки 30+ дней (число случаев): да",
          "points_below_avg": 21.0
        },
        {
          "feature": "tax_debt_amount",
          "text": "Есть налоговая задолженность",
          "detail": "Налоговая недоимка: да",
          "points_below_avg": 15.1
        }
      ],
      "points": {
        "account_margin": {
          "points": 35,
          "bin": "(2%; 4%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 26,
          "bin": "≤ 0.2",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 0,
          "bin": "да",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 0,
          "bin": "да",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 19,
          "bin": "(5.6; 11]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 14,
          "bin": "(0.094; 0.22]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 27,
          "bin": "> 66 млн ₽",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 47,
          "bin": "> 92%",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 7,
          "bin": "нет",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "approved",
    "reasons": [
      "Запрошенные условия соответствуют правилам демо"
    ],
    "next_steps": "Примите условия, чтобы перейти к подписанию",
    "offer_ratio": 1.0
  },
  {
    "login": "demo08@alfa-demo.test",
    "monthly_revenue": 21000000,
    "bki_monthly_payment": 900000,
    "key": "investment",
    "title": "Инвестиционный кредит, сильная компания -> одобрение с оффером",
    "name": "ООО «Техно Маш»",
    "inn": "0299900083",
    "product_id": "INV",
    "amount": "25000000.00",
    "term_months": 60,
    "purpose": "покупка оборудования",
    "type": "OOO",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2015-10-20",
        "okved": "25.11",
        "region": "Республика Башкортостан",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "240000000.00",
        "tax_debt": "0.00",
        "employees": 27
      },
      "bki": {
        "active_loans": 2,
        "overdue_days_max": 0,
        "requests_30d": 0
      }
    },
    "scoring": {
      "score": 655,
      "pd": 0.00296,
      "grade": "A",
      "grade_name": "минимальный риск",
      "reasons": [],
      "points": {
        "account_margin": {
          "points": 49,
          "bin": "(4%; 9%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 26,
          "bin": "≤ 0.2",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 24,
          "bin": "нет",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 19,
          "bin": "(5.6; 11]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 20,
          "bin": "(0.05; 0.094]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 27,
          "bin": "> 66 млн ₽",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 34,
          "bin": "(56%; 92%]",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 7,
          "bin": "нет",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "approved",
    "reasons": [
      "Запрошенные условия соответствуют правилам демо"
    ],
    "next_steps": "Примите условия, чтобы перейти к подписанию",
    "offer_ratio": 1.0
  },
  {
    "login": "demo09@alfa-demo.test",
    "monthly_revenue": 1575000,
    "bki_monthly_payment": 90000,
    "key": "seasonal",
    "title": "Сезонный агробизнес -> урезанный овердрафт",
    "name": "ИП Сидоров Николай Андреевич",
    "inn": "269990000990",
    "product_id": "OVD",
    "amount": "4500000.00",
    "term_months": 12,
    "purpose": "кассовый разрыв",
    "type": "IP",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2022-04-20",
        "okved": "01.11",
        "region": "Ставропольский край",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "18000000.00",
        "tax_debt": "0.00",
        "employees": 4
      },
      "bki": {
        "active_loans": 1,
        "overdue_days_max": 0,
        "requests_30d": 0
      }
    },
    "scoring": {
      "score": 574,
      "pd": 0.04693,
      "grade": "D",
      "grade_name": "умеренный",
      "reasons": [
        {
          "feature": "turnover_cv",
          "text": "Нестабильные поступления на счёт",
          "detail": "Нестабильность оборотов (коэф. вариации): > 0.48",
          "points_below_avg": 12.2
        },
        {
          "feature": "business_age_years",
          "text": "Небольшой срок работы бизнеса",
          "detail": "Возраст бизнеса, лет: (1.3; 5.6]",
          "points_below_avg": 8.4
        },
        {
          "feature": "pti",
          "text": "Высокая нагрузка платежами относительно оборота",
          "detail": "Платежи по кредитам (с новым) / месячный оборот: (0.22; 0.62]",
          "points_below_avg": 3.8
        }
      ],
      "points": {
        "account_margin": {
          "points": 35,
          "bin": "(2%; 4%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 0,
          "bin": "> 0.48",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 24,
          "bin": "нет",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 11,
          "bin": "(1.3; 5.6]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 9,
          "bin": "(0.22; 0.62]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 20,
          "bin": "(8.9 млн ₽; 66 млн ₽]",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 19,
          "bin": "нет данных",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 7,
          "bin": "нет",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "manual_review",
    "reasons": [
      "Оценка риска или недостаточная кредитная история требуют проверки сотрудником"
    ],
    "next_steps": "Заявка ожидает проверки сотрудником"
  },
  {
    "login": "demo10@alfa-demo.test",
    "monthly_revenue": 2625000,
    "bki_monthly_payment": 0,
    "key": "shell",
    "title": "Массовый адрес + дисквалификация -> отказ",
    "name": "ООО «Берег»",
    "inn": "7799900101",
    "product_id": "EXP",
    "amount": "2500000.00",
    "term_months": 12,
    "purpose": "срочные расходы",
    "type": "OOO",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2025-11-25",
        "okved": "46.11",
        "region": "Москва",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "30000000.00",
        "tax_debt": "0.00",
        "employees": 4
      },
      "bki": {
        "active_loans": 0,
        "overdue_days_max": 0,
        "requests_30d": 2
      }
    },
    "scoring": {
      "score": 564,
      "pd": 0.06511,
      "grade": "E",
      "grade_name": "повышенный",
      "reasons": [
        {
          "feature": "business_age_years",
          "text": "Небольшой срок работы бизнеса",
          "detail": "Возраст бизнеса, лет: ≤ 1.3",
          "points_below_avg": 19.4
        },
        {
          "feature": "turnover_cv",
          "text": "Нестабильные поступления на счёт",
          "detail": "Нестабильность оборотов (коэф. вариации): > 0.48",
          "points_below_avg": 12.2
        },
        {
          "feature": "account_margin",
          "text": "Низкий чистый приток денег по счёту",
          "detail": "Чистый приток по счёту, доля оборота: (-3%; 2%]",
          "points_below_avg": 10.2
        }
      ],
      "points": {
        "account_margin": {
          "points": 24,
          "bin": "(-3%; 2%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 0,
          "bin": "> 0.48",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 24,
          "bin": "нет",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 0,
          "bin": "≤ 1.3",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 20,
          "bin": "(0.05; 0.094]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 20,
          "bin": "(8.9 млн ₽; 66 млн ₽]",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 27,
          "bin": "(22%; 56%]",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 0,
          "bin": "да",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "rejected",
    "reasons": [
      "Руководитель компании дисквалифицирован"
    ],
    "next_steps": "Вы можете посмотреть причины решения и условия других продуктов"
  },
  {
    "login": "demo11@alfa-demo.test",
    "monthly_revenue": 2450000,
    "bki_monthly_payment": 150000,
    "key": "borderline",
    "title": "Пограничный -> ручной разбор",
    "name": "ООО «Кофеин»",
    "inn": "5499900114",
    "product_id": "OBOR",
    "amount": "4000000.00",
    "term_months": 18,
    "purpose": "пополнение оборотных средств",
    "type": "OOO",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2024-04-19",
        "okved": "56.11",
        "region": "Новосибирская область",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "28000000.00",
        "tax_debt": "0.00",
        "employees": 4
      },
      "bki": {
        "active_loans": 2,
        "overdue_days_max": 32,
        "requests_30d": 0
      }
    },
    "scoring": {
      "score": 555,
      "pd": 0.08687,
      "grade": "E",
      "grade_name": "повышенный",
      "reasons": [
        {
          "feature": "dpd30_count",
          "text": "Были просрочки по кредитам",
          "detail": "Просрочки 30+ дней (число случаев): да",
          "points_below_avg": 21.0
        },
        {
          "feature": "account_margin",
          "text": "Низкий чистый приток денег по счёту",
          "detail": "Чистый приток по счёту, доля оборота: (-3%; 2%]",
          "points_below_avg": 10.2
        },
        {
          "feature": "business_age_years",
          "text": "Небольшой срок работы бизнеса",
          "detail": "Возраст бизнеса, лет: (1.3; 5.6]",
          "points_below_avg": 8.4
        }
      ],
      "points": {
        "account_margin": {
          "points": 24,
          "bin": "(-3%; 2%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 10,
          "bin": "(0.3; 0.41]",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 0,
          "bin": "да",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 11,
          "bin": "(1.3; 5.6]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 14,
          "bin": "(0.094; 0.22]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 20,
          "bin": "(8.9 млн ₽; 66 млн ₽]",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 20,
          "bin": "(1%; 22%]",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 7,
          "bin": "нет",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "manual_review",
    "reasons": [
      "Оценка риска или недостаточная кредитная история требуют проверки сотрудником"
    ],
    "next_steps": "Заявка ожидает проверки сотрудником"
  },
  {
    "login": "demo12@alfa-demo.test",
    "monthly_revenue": 262500,
    "bki_monthly_payment": 0,
    "key": "inconsistent",
    "title": "Заявленная выручка не бьётся с оборотами -> уточнение данных",
    "name": "ИП Козлова Анна Дмитриевна",
    "inn": "639990001233",
    "product_id": "OBOR",
    "amount": "3000000.00",
    "term_months": 12,
    "purpose": "пополнение оборотных средств",
    "type": "IP",
    "enrichment": {
      "egrul": {
        "status": "Действует",
        "registered_at": "2024-10-19",
        "okved": "74.11",
        "region": "Самарская область",
        "liquidation": false
      },
      "fns": {
        "revenue_last_year": "3000000.00",
        "tax_debt": "0.00",
        "employees": 1
      },
      "bki": {
        "active_loans": 0,
        "overdue_days_max": 0,
        "requests_30d": 0
      }
    },
    "scoring": {
      "score": 600,
      "pd": 0.01961,
      "grade": "C",
      "grade_name": "умеренно низкий",
      "reasons": [
        {
          "feature": "business_age_years",
          "text": "Небольшой срок работы бизнеса",
          "detail": "Возраст бизнеса, лет: (1.3; 5.6]",
          "points_below_avg": 8.4
        },
        {
          "feature": "pti",
          "text": "Высокая нагрузка платежами относительно оборота",
          "detail": "Платежи по кредитам (с новым) / месячный оборот: (0.62; 1.3]",
          "points_below_avg": 7.8
        },
        {
          "feature": "log_revenue_12m",
          "text": "Небольшой оборот по счёту",
          "detail": "Оборот по счёту за 12 мес: (1.2 млн ₽; 3.3 млн ₽]",
          "points_below_avg": 4.9
        }
      ],
      "points": {
        "account_margin": {
          "points": 49,
          "bin": "(4%; 9%]",
          "max_points": 60,
          "avg_points": 34.23
        },
        "turnover_cv": {
          "points": 26,
          "bin": "≤ 0.2",
          "max_points": 26,
          "avg_points": 12.18
        },
        "tax_debt_amount": {
          "points": 20,
          "bin": "нет",
          "max_points": 20,
          "avg_points": 15.1
        },
        "dpd30_count": {
          "points": 24,
          "bin": "нет",
          "max_points": 24,
          "avg_points": 21.0
        },
        "business_age_years": {
          "points": 11,
          "bin": "(1.3; 5.6]",
          "max_points": 44,
          "avg_points": 19.35
        },
        "pti": {
          "points": 5,
          "bin": "(0.62; 1.3]",
          "max_points": 24,
          "avg_points": 12.78
        },
        "arbitration_cases": {
          "points": 16,
          "bin": "нет",
          "max_points": 16,
          "avg_points": 14.58
        },
        "log_revenue_12m": {
          "points": 10,
          "bin": "(1.2 млн ₽; 3.3 млн ₽]",
          "max_points": 27,
          "avg_points": 14.87
        },
        "equity_ratio": {
          "points": 19,
          "bin": "нет данных",
          "max_points": 47,
          "avg_points": 21.31
        },
        "inquiries_30d": {
          "points": 7,
          "bin": "нет",
          "max_points": 7,
          "avg_points": 5.01
        }
      },
      "model_version": "scorecard-v1-20261019"
    },
    "outcome": "info_requested",
    "reasons": [
      "Нужны дополнительные данные для рассмотрения заявки"
    ],
    "next_steps": "Дополните данные и отправьте их на повторную оценку",
    "info_request": {
      "message": "Дополните сведения о компании",
      "fields": [
        {
          "key": "declared_revenue",
          "label": "Уточнённая годовая выручка, ₽",
          "type": "number",
          "required": true
        }
      ]
    },
    "after_info": {
      "outcome": "rejected",
      "reasons": [
        "Оборот по счёту ниже минимума выбранного продукта"
      ],
      "next_steps": "Вы можете посмотреть причины решения и условия других продуктов"
    }
  }
];
