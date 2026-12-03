
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { chromium, devices } = require(process.env.VERDICT_PLAYWRIGHT || "playwright");
const base = process.env.VERDICT_URL || "http://127.0.0.1:8016";

async function open(page) {
  await page.goto(base);
  await page.getByRole("button", {name:"Новый случай", exact:true}).waitFor();
}
async function next(page) {
  await page.getByRole("button",{name:"Далее",exact:true}).click();
}
async function submit(page, text = "Проверить назначения") {
  const request = page.waitForRequest(req => req.method()==="POST" && req.url().endsWith("/api/v1/analyses/extended"));
  const response = page.waitForResponse(res => res.request().method()==="POST" && res.url().endsWith("/api/v1/analyses/extended"));
  await page.getByRole("button",{name:text,exact:true}).click();
  const raw = await response;
  assert.equal(raw.status(), 200, await raw.text());
  await page.getByRole("button", {name:"Скачать JSON"}).waitFor();
  await page.waitForFunction(() => !document.getElementById("export").disabled);
  const fullReport = await raw.json();
  return {input:(await request).postDataJSON(), output:fullReport.analysis, fullReport};
}
async function example(page, fixture) {
  await open(page);
  assert.equal(await page.locator("#report").isVisible(), false);
  assert.equal(await page.getByLabel("Возраст, лет").isVisible(), false);
  await page.getByRole("button",{name:"Посмотреть пример"}).click();
  await page.getByRole("heading",{name:"О пациенте",level:2}).waitFor();
  assert.equal(await page.getByLabel("Возраст, лет").inputValue(), String(fixture.patient.age_years));
  await next(page);
  assert.equal(await page.getByLabel("Название препарата").count(), 3);
  assert.ok(await page.locator("#medication-options option").count());
  await next(page);
  await next(page);
  assert.equal(await page.getByRole("button",{name:"Изменить — О пациенте",exact:true}).count(),1);
  const check = await submit(page);
  assert.deepEqual(check.input,fixture);
  assert.ok(check.output.medications.some(item=>item.verdict==="deviates"));
  const excerpt = page.locator("#medications summary").getByText("Показать фрагмент КР",{exact:true}).first();
  await excerpt.click();
  const evidence = excerpt.locator("..");
  assert.ok(await evidence.locator("blockquote").first().isVisible());
  assert.match(await evidence.locator("a").first().getAttribute("href"),/^https:/);
  await evidence.getByText("Контекст цитаты",{exact:true}).first().click();
  await page.waitForFunction(() => !document.body.innerText.includes("Загружается фрагмент"));
  return check;
}

async function fromDocuments(page) {
  await open(page);
  await page.getByRole("button",{name:"Новый случай",exact:true}).click();
  const age = page.getByLabel("Возраст, лет");
  await age.fill("131");
  await age.press("Tab");
  await next(page);
  assert.equal(await age.getAttribute("aria-invalid"),"true");
  assert.equal(await age.evaluate(el=>document.activeElement===el),true);
  await age.fill("68");
  await page.getByLabel("Пол",{exact:true}).selectOption("male");
  await page.getByRole("button",{name:"Добавить диагноз"}).click();
  assert.equal(await page.getByLabel("Диагноз или код МКБ-10").evaluate(el=>document.activeElement===el),true);
  await page.getByLabel("Диагноз или код МКБ-10").fill("Артериальная гипертензия (I10)");
  await page.getByLabel("Стадия",{exact:true}).fill("2");
  await page.getByLabel("Степень",{exact:true}).fill("2");
  await page.getByRole("button",{name:"Добавить диагноз"}).click();
  await page.getByLabel("Диагноз или код МКБ-10").last().fill("E11.9");
  await page.getByRole("checkbox",{name:"Все диагнозы из выписки перечислены"}).check();
  await next(page);
  await page.getByLabel("Что известно о лекарствах").selectOption("partial");
  await page.getByRole("button",{name:"Добавить препарат"}).click();
  await page.getByLabel("Название препарата").fill("Метформин");
  await page.getByLabel("Как записана доза").selectOption("per_day");
  await page.getByLabel("Сколько за сутки?").fill("500");
  await page.getByLabel("В каких единицах?").fill("мг");
  await next(page);
  await page.getByRole("button",{name:"Добавить показатель"}).click();
  await page.getByLabel("Название показателя").selectOption("potassium");
  assert.equal(await page.getByLabel("Единица из бланка").getAttribute("placeholder"),"mmol/L");
  await page.getByLabel("Значение",{exact:true}).fill("4.3");
  await page.getByLabel("Единица из бланка").fill("ммоль/л");
  await next(page);
  await page.getByRole("button",{name:"Изменить — Лекарства",exact:true}).click();
  assert.equal(await page.getByLabel("Сколько за сутки?").inputValue(),"500");
  await page.getByRole("button",{name:"Назад",exact:true}).click();
  assert.equal(await age.inputValue(),"68");
  await page.locator("#step-list").getByRole("button",{name:/Проверка данных/}).click();
  const check = await submit(page);
  assert.deepEqual(check.input.patient.diagnoses.map(row=>row.icd10),["I10","E11.9"]);
  assert.equal(check.input.patient.medication_list_complete,false);
  assert.equal(check.input.patient.medications[0].regimen.doses[0].basis,"per_day");
  assert.equal(check.input.patient.observations[0].unit,"ммоль/л");
}

async function clarify(page, fixture) {
  await open(page);
  const imported = structuredClone(fixture);
  imported.patient.observations = imported.patient.observations.filter(item=>item.code!=="egfr");
  await page.locator("#import").setInputFiles({name:"case.json", mimeType:"application/json",buffer:Buffer.from(JSON.stringify(imported))});
  await page.getByRole("heading",{name:"Проверка данных",level:2}).waitFor();
  const first = await submit(page);
  assert.ok(first.output.missing_data.some(item=>item.missing_fields.includes("observations.egfr")));
  await page.locator("#missing").getByRole("button",{name:/Уточнить данные — рСКФ/}).first().click();
  await page.getByRole("heading",{name:"Анализы и измерения",level:2}).waitFor();
  const added = page.locator(".entry").filter({has:page.locator('select:has(option[value="egfr"]:checked)')});
  const result = added.getByLabel("Значение",{exact:true});
  assert.equal(await result.evaluate(el=>document.activeElement===el),true);
  assert.equal(await result.inputValue(),"");
  await result.fill("42");
  await added.getByLabel("Единица из бланка").fill("mL/min/1.73m2");
  await next(page);
  const saved = await submit(page,"Пересчитать");
  assert.equal(saved.input.patient.observations.at(-1).code,"egfr");
  assert.ok(!saved.output.missing_data.some(item=>item.missing_fields.includes("observations.egfr")));
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button",{name:"Скачать JSON"}).click();
  assert.deepEqual(JSON.parse(await fs.readFile(await (await downloadPromise).path(),"utf8")),saved.output);
}

async function failureAndEmpty(page) {
  await open(page);
  await page.getByRole("button",{name:"Новый случай",exact:true}).click();
  await next(page);
  await page.getByLabel("Что известно о лекарствах").selectOption("none");
  assert.equal(await page.getByRole("button",{name:"Добавить препарат"}).isVisible(),false);
  await next(page);
  await next(page);
  let unblock;
  await page.route("**/api/v1/analyses/extended", async route => {
    await new Promise(resolve=>{unblock=resolve;});
    await route.abort();
  });
  await page.getByRole("button",{name:"Проверить назначения"}).click();
  await page.getByRole("button",{name:"Проверяем…"}).waitFor();
  assert.equal(await page.getByRole("button",{name:"Проверяем…"}).isDisabled(),true);
  while (!unblock) await new Promise(resolve=>setTimeout(resolve,10));
  unblock();
  await page.getByText("Не удалось получить ответ от сервиса.",{exact:false}).waitFor();
  await page.unroute("**/api/v1/analyses/extended");
  const check = await submit(page);
  assert.deepEqual(check.input.patient.medications,[]);
  assert.equal(check.input.patient.medication_list_complete,true);
  await page.getByRole("button",{name:"Изменить данные"}).click();
  await page.getByRole("button",{name:"Изменить — Лекарства",exact:true}).click();
  await page.getByLabel("Что известно о лекарствах").selectOption("");
  await next(page);
  await next(page);
  const unknown = await submit(page,"Пересчитать");
  assert.ok(!("medications" in unknown.input.patient));
  assert.equal(unknown.input.patient.medication_list_complete,false);
}

async function therapyScenario(page) {
  await open(page);
  await page.getByRole("button",{name:"Пример с взаимодействиями",exact:true}).click();
  await page.locator("#step-list").getByRole("button",{name:/Проверка данных/}).click();
  const first = await submit(page);
  assert.ok(first.fullReport.interactions.some(item=>item.state==="supported"));
  await page.getByRole("heading",{name:"Взаимодействия и дублирование"}).waitFor();
  await page.getByText("Показать граф назначений",{exact:true}).click();
  await page.locator(".therapy-edges button").first().click();
  assert.ok(await page.locator(".therapy-graph .therapy-pair summary").first().isVisible());
  await page.getByText("Варианты для «Сиофор 500»",{exact:true}).click();
  const options = page.locator(".therapy-options").filter({hasText:"Варианты для «Сиофор 500»"});
  await options.getByRole("button",{name:"Проверить вариант схемы"}).first().click();
  const alternative = await submit(page);
  assert.ok(alternative.input.patient.medications.some(item=>item.name==="Глюкофаж 500"));
  await page.getByRole("heading",{name:"Сравнение с исходной схемой"}).waitFor();
  const exported = page.waitForEvent("download");
  await page.getByRole("button",{name:"Скачать расширенный JSON"}).click();
  assert.deepEqual(JSON.parse(await fs.readFile(await (await exported).path(),"utf8")),alternative.fullReport);
  await page.getByRole("button",{name:"Вернуть исходную схему"}).click();
  await page.getByText("Сиофор 500",{exact:true}).first().waitFor();
}

async function goutExample(page) {
  await open(page);
  await page.getByText("Дополнительно",{exact:true}).click();
  await page.getByRole("button",{name:"Учебный пример с подагрой",exact:true}).click();
  await page.locator("#step-list").getByRole("button",{name:/Проверка данных/}).click();
  const result = await submit(page);
  assert.ok(result.output.coverage.some(item=>item.source_id==="936_1"));
  assert.equal(result.output.medications[0].indication_status,"supported");
  const pair = page.locator("#therapy").getByRole("heading",{name:"Кларитромицин + Колхицин",exact:true});
  await pair.waitFor();
  await pair.locator("..").getByText("Показать фрагмент КР",{exact:true}).click();
  await pair.locator("..").getByText(/повышают уровень колхицина/).waitFor();
}

async function main() {
  const browser = await chromium.launch({executablePath:process.env.VERDICT_CHROME || undefined});
  try {
    const exampleRequest = await fetch(base + "/api/v1/demo");
    const fixture = await exampleRequest.json();
    const context = await browser.newContext({viewport:{width:1440,height:950},acceptDownloads:true});
    const page = await context.newPage();
    page.on("pageerror",error=>console.error(error));
    if (process.env.VERDICT_SHOTS) {
      await open(page);
      await page.screenshot({path:process.env.VERDICT_SHOTS + "/welcome.png"});
      await page.getByRole("button",{name:"Посмотреть пример"}).click();
      await page.getByRole("heading",{name:"О пациенте",level:2}).waitFor();
      await page.screenshot({path:process.env.VERDICT_SHOTS + "/wizard.png"});
    }
    const desktop = await example(page,fixture);
    if (process.env.VERDICT_BASELINE) {
      const baseline = await fetch(process.env.VERDICT_BASELINE + "/api/v1/analyses", {
        method:"POST", headers:{"Content-Type":"application/json"},body:JSON.stringify(fixture),
      });
      assert.deepEqual(await baseline.json(),desktop.output);
    }
    await fromDocuments(page);
    await clarify(page,fixture);
    await failureAndEmpty(page);
    await therapyScenario(page);
    await goutExample(page);
    const mobile = await browser.newContext({...devices["iPhone 13"],acceptDownloads:true});
    const phone = await mobile.newPage();
    const phoneReport = await example(phone,fixture);
    assert.deepEqual(phoneReport.output,desktop.output);
    await fromDocuments(phone);
    await therapyScenario(phone);
    await goutExample(phone);
    for (const width of [320,390,768,1024,1440]) {
      await page.setViewportSize({width,height:800});
      await open(page);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
      await page.getByRole("button",{name:"Посмотреть пример"}).click();
      await page.getByRole("heading",{name:"О пациенте",level:2}).waitFor();
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
      if (width===390 && process.env.VERDICT_SHOTS) await page.screenshot({path:process.env.VERDICT_SHOTS + "/mobile.png"});
    }
    console.log("Desktop and phone browser flows passed.");
  } finally { await browser.close(); }
}

main().catch(error=>{console.error(error);process.exitCode=1;});
