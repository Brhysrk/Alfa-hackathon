---
title: Smart Credit Cabinet
emoji: 🏦
colorFrom: red
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

Демонстрация «Умного кредитного кабинета» для хакатона. Все данные синтетические. Внешние проверки, документы,
подписание и выдача имитируются; договор не оформляется, деньги не переводятся.

Клиенты входят как `demo01@alfa-demo.test` … `demo12@alfa-demo.test`, сотрудники - как
`manager01@alfa-demo.test` или `manager02@alfa-demo.test`. Общий пароль задаётся секретом `DEMO_PASSWORD`
в настройках Space и передаётся участникам отдельно.
