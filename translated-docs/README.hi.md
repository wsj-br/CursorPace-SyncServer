# CursorPace सिंक सर्वर

<p align="center">
  <img src="../app/static/cursor_pace.png" alt="CursorPace Sync Server" width="150">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <a href="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml"><img alt="Release workflow" src="https://github.com/wsj-br/CursorPace-SyncServer/actions/workflows/release.yml/badge.svg"></a>
</p>

एक हल्का सर्वर जो कई [CursorPace](https://github.com/wsj-br/CursorPace) डेस्कटॉप इंस्टेंस को एक मानक उपयोग डेटासेट साझा करने देता है। प्रत्येक मशीन अपने उपयोग नमूने और बिलिंग-साइकिल सीमाएँ भेजती है, और मर्ज की गई स्थिति को वापस खींचती है।

<small id="lang-list">[English](../README.md) · [Português (Brasil)](./README.pt-BR.md) · [Deutsch](./README.de.md) · [Español](./README.es.md) · [Français](./README.fr.md) · [हिन्दी](./README.hi.md) · [日本語](./README.ja.md) · [한국어](./README.ko.md) · [简体中文](./README.zh-Hans.md) · [繁體中文](./README.zh-Hant.md)</small>

## सामग्री

- [सुविधाएँ](#features)
- [त्वरित शुरुआत](#quick-start)
- [कॉन्फ़िगरेशन](#configuration)
- [CursorPace ऐप्स को कनेक्ट करना](#connecting-cursorpace-apps)
- [अपग्रेड करना](#upgrading)
- [API सारांश](#api-summary)
- [बैकअप और पुनर्स्थापना](#backup-and-restore)
- [विकास](#development)
- [लाइसेंस](#license)

## सुविधाएँ

- प्रति सर्वर एक साझा डेटासेट; सभी मशीनों से नमूने मर्ज किए जाते हैं।
- प्रति-मशीन बेयरर टोकन, एडमिन वेब UI से जारी और रद्द किए जाते हैं।
- डिवाइस, डेटा और बैकअप के लिए एडमिन UI, भाषा चयनकर्ता के साथ।
- CursorPace ऐप बैकअप ज़िप और एक पूर्ण सर्वर स्नैपशॉट का आयात और निर्यात।
- एकल डॉकर कंटेनर, SQLite स्टोरेज, कोई बाहरी सेवाएँ नहीं।

सर्वर कभी भी Cursor से बात नहीं करता है। डेस्कटॉप क्लाइंट स्वयं उपयोग प्राप्त करते हैं और केवल नमूने और साइकिल सीमाएँ/इतिहास को दोहराते हैं।

> **सुरक्षा नोट:** सर्वर प्लेन HTTP पर चलता है और एक विश्वसनीय LAN के लिए अभिप्रेत है। TLS दायरे से बाहर है; यदि आपको इसकी आवश्यकता है तो इसे अपने स्वयं के रिवर्स प्रॉक्सी के पीछे रखें।

## त्वरित शुरुआत

आवश्यकताएँ: कंपोज़ प्लगइन के साथ डॉकर।

प्रकाशित इमेज `ghcr.io/wsj-br/cursorpace-syncserver` (संस्करण टैग और `latest`) है। `production.yml` इसे स्थानीय बिल्ड के बिना चलाता है, SQLite डेटाबेस और सेशन कुंजी को एक नामित `/data` वॉल्यूम में रखता है, और होस्ट या डॉकर रीस्टार्ट के बाद कंटेनर को रीस्टार्ट करता है।

1. सर्वर पर डिप्लॉयमेंट डायरेक्टरी में, कंपोज़ फ़ाइल डाउनलोड करें:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/wsj-br/CursorPace-SyncServer/main/production.yml \
     -o cursorpace-syncserver.yml
   ```

2. वैकल्पिक रूप से इसके बगल में `.env` बनाएँ ताकि एक रिलीज़ को पिन किया जा सके और/या होस्ट पोर्ट को बदला जा सके:

   ```dotenv
   CURSORPACE_VERSION=1.2.3
   SYNC_PORT=7050
   ```

3. पुल करें और शुरू करें:

   ```bash
   docker compose -f cursorpace-syncserver.yml pull
   docker compose -f cursorpace-syncserver.yml up -d
   docker compose -f cursorpace-syncserver.yml ps
   ```

4. `http://server:7050/login` (या अपना `SYNC_PORT`) खोलें और डिफ़ॉल्ट पासवर्ड `cursorpace01` से साइन इन करें। आपको तुरंत एक नया एडमिन पासवर्ड चुनना होगा।

## कॉन्फ़िगरेशन

| वेरिएबल | आवश्यक | डिफ़ॉल्ट | अर्थ |
|---|---|---|---|
| `CURSORPACE_VERSION` | नहीं | `latest` | प्रोडक्शन कंपोज़ इमेज टैग। पुनरुत्पादनीय अपग्रेड के लिए एक रिलीज़ टैग पिन करें। |
| `SYNC_PORT` | नहीं | `7050` | प्रोडक्शन कंपोज़ होस्ट पोर्ट। |
| `DATA_DIR` | नहीं | `/data` | `sync.db` और सेशन फ़ाइल `.secret_key` रखता है; इसे एक वॉल्यूम पर रखें। |
| `PORT` | नहीं | `7050` | कंटेनर लिसन पोर्ट। |

पहली बूट पर सर्वर डिफ़ॉल्ट एडमिन पासवर्ड का हैश स्टोर करता है और यदि गुम हो तो `$DATA_DIR/.secret_key` (मोड `0600`) में एक रैंडम सेशन सीक्रेट लिखता है।

एडमिन हेडर और लॉगिन स्क्रीन में एक **भाषा** चयनकर्ता शामिल है। `?lang=` और `cursorpace_lang` कुकी `app/locales/ui-languages.json` में से लोकेल चुनते हैं। पुश/पुल एपीआई त्रुटि टेक्स्ट अंग्रेजी में रहता है।

## CursorPace ऐप्स को कनेक्ट करना

1. **टोकन** में, प्रति मशीन एक एपीआई टोकन बनाएं और दिखाए जाने पर उसे कॉपी करें।
2. प्रत्येक CursorPace ऐप की सेटिंग्स में, सिंक यूआरएल को `http://server:7050` पर सेट करें (यदि भिन्न हो तो अपना `SYNC_PORT` उपयोग करें) और उस मशीन का टोकन पेस्ट करें।

## अपग्रेड करना

`.env` में वांछित `CURSORPACE_VERSION` सेट करें और [त्वरित शुरुआत](#quick-start) से पुल और `up -d` कमांड चलाएं। नामित वॉल्यूम अपडेट के दौरान `sync.db`, टोकन, सैंपल, साइकिल डेटा और सेशन सीक्रेट रखता है।

## एपीआई सारांश

बेस पाथ `/api/v1`। प्रमाणित राउट्स को `Authorization: Bearer <token>` की आवश्यकता होती है।

| मेथड और पाथ | प्रमाणीकरण | विवरण |
|---|---|---|
| `GET /healthz` | कोई नहीं | `{"status": "ok"}` लौटाता है। |
| `POST /api/v1/push` | बेयरर | सैंपल और साइकिल बाउंड्स को मर्ज करता है (स्पेक §6.3)। वर्तमान साइकिल के भीतर, एक सैंपल जिसका कर्सर या अन्य प्रतिशत पीछे जाता है, उसे हटा दिया जाता है (और एक संग्रहीत डिप हटा दिया जाता है)। प्रति अनुरोध अधिकतम 50,000 सैंपल। |
| `GET /api/v1/pull` | बेयरर | पूर्ण कैनोनिकल स्थिति लौटाता है (स्पेक §6.4)। |

पूरा कॉन्ट्रैक्ट [`dev/sync-server-implementation-plan.md`](../dev/sync-server-implementation-plan.md) में है।

## बैकअप और पुनर्स्थापना

**बैकअप** पेज दो प्रकार की ज़िप फ़ाइलों को संभालता है:

- **CursorPace ऐप बैकअप**
  - **ऐप बैकअप निर्यात करें** `cursorpace-backup-<stamp>.zip`
    (`manifest.json`, `settings.json`, `usage-samples.json`) डाउनलोड करता है।
  - **ऐप बैकअप आयात करें** ऐप द्वारा बनाई गई ज़िप फ़ाइलों को स्वीकार करता है। डिफ़ॉल्ट रूप से यह एक ही लेनदेन में उपयोग के नमूने और बिलिंग-चक्र डेटा को बदल देता है। नमूनों (पहले लिखने वाले की जीत) और चक्र सीमाओं को पुश के समान नियमों का उपयोग करके जोड़ने के लिए मर्ज विकल्प चुनें, जिसमें चक्र के भीतर की कमी को छोड़ना भी शामिल है। API टोकन नहीं बदले जाते हैं।
- **सिंक सर्वर बैकअप**
  - **सर्वर बैकअप निर्यात करें** `cursorpace-sync-backup-<stamp>.zip`
    (`manifest.json`, `sync.db`, `secret_key`) डाउनलोड करता है।
  - **सर्वर बैकअप आयात करें** डेटाबेस, API टोकन, एडमिन पासवर्ड और सत्र रहस्य को बदल देता है। सबमिट करने से पहले फ़ॉर्म पर पुष्टि करें।

## विकास

स्थानीय सेटअप, परीक्षण, इमेज बिल्ड और रिलीज़ वर्कफ़्लो को
[`dev/DEVEL.md`](../dev/DEVEL.md) में प्रलेखित किया गया है। परिवर्तन
[`dev/CHANGELOG.md`](../dev/CHANGELOG.md) में ट्रैक किए जाते हैं।

## लाइसेंस

[MIT लाइसेंस](../LICENSE) के तहत जारी किया गया।
