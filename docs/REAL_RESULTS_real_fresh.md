# Real-data results (public documents)

- Documents: **120** (cord: 20, sroie: 100)
- Reading mode: `image`
- Model: `gemini-3.5-flash-lite`
- Sources: CORD v2 (CC BY 4.0), SROIE 2019, RVL-CDIP invoices labelled by hand.
- Small sample, so every percentage has a wide margin of error.

## Field accuracy (only fields that have a label)

| Field | Correct | Notes |
|---|---|---|
| vendor | 97.0% (97/100; 95% range 92-99%) | SROIE and hand-labelled invoices (CORD has no store names) |
| date | 98.0% (97/99; 95% range 93-99%) | SROIE and hand-labelled invoices (CORD has no dates) |
| total | 99.2% (119/120; 95% range 95-100%) | all sources |

## Routing (the number that matters in real use)

- Every labelled field right: 95.0% (114/120; 95% range 90-98%)
- Auto-approved: 30.0% (36/120; 95% range 23-39%)
- **Auto-approved but wrong: 8.3% (3/36; 95% range 3-22%)**
- Sent to review: 70.0% (84/120; 95% range 61-77%)
- Crashed: 0

## Calibrate half vs test half (thresholds may only be chosen on the first)

- **calibrate** (60 docs): total right 100.0% (60/60; 95% range 94-100%); auto-approved 35.0% (21/60; 95% range 24-48%); approved but wrong 4.8% (1/21; 95% range 1-23%)
- **test** (60 docs): total right 98.3% (59/60; 95% range 91-100%); auto-approved 25.0% (15/60; 95% range 16-37%); approved but wrong 13.3% (2/15; 95% range 4-38%)

## Documents with no validation errors (does the confidence gate separate right from wrong?)

| Document | Status | All fields right | Lowest confidence | Lowest field |
|---|---|---|---|---|
| sroie-f020 | approved | yes | 0.86 | currency |
| sroie-f026 | approved | yes | 0.86 | currency |
| sroie-f027 | approved | yes | 0.96 | vendor |
| sroie-f028 | approved | yes | 0.86 | currency |
| sroie-f031 | approved | yes | 0.81 | invoice_number |
| sroie-f036 | approved | yes | 0.76 | subtotal |
| sroie-f038 | approved | yes | 0.86 | currency |
| sroie-f039 | approved | NO | 0.86 | currency |
| sroie-f041 | approved | yes | 0.86 | currency |
| sroie-f044 | approved | yes | 0.96 | vendor |
| sroie-f045 | approved | yes | 0.86 | currency |
| sroie-f050 | approved | yes | 0.86 | currency |
| sroie-f052 | approved | yes | 0.91 | currency |
| sroie-f053 | approved | yes | 0.86 | currency |
| sroie-f055 | approved | yes | 0.86 | currency |
| sroie-f058 | approved | yes | 0.76 | currency |
| sroie-f064 | approved | yes | 0.81 | currency |
| sroie-f072 | approved | yes | 0.76 | currency |
| sroie-f076 | approved | yes | 0.86 | currency |
| sroie-f078 | approved | yes | 0.86 | subtotal |
| sroie-f080 | approved | yes | 0.91 | vendor |
| sroie-f081 | approved | yes | 0.86 | currency |
| sroie-f086 | approved | yes | 0.86 | currency |
| sroie-f087 | approved | yes | 0.76 | currency |
| sroie-f088 | approved | yes | 0.86 | currency |
| sroie-f093 | approved | yes | 0.91 | vendor |
| sroie-f094 | approved | yes | 0.91 | line_items |
| sroie-f096 | approved | yes | 0.76 | currency |
| sroie-f098 | approved | yes | 0.76 | currency |
| sroie-f103 | approved | yes | 0.86 | currency |
| sroie-f105 | approved | yes | 0.91 | vendor |
| sroie-f109 | approved | NO | 0.86 | currency |
| sroie-f111 | approved | yes | 0.86 | currency |
| sroie-f114 | approved | yes | 0.86 | currency |
| sroie-f116 | approved | NO | 0.86 | currency |
| sroie-f119 | approved | yes | 0.91 | vendor |

## Text read vs picture read (final answer = picture read)

Documents with both reads: **120**. A field is compared only where a label exists.

| Field | Reads agree | Agree and right | Disagree: picture right | Disagree: text right | Disagree: both wrong |
|---|---|---|---|---|---|
| vendor | 92/100 | 89/92 | 8 | 0 | 0 |
| date | 83/99 | 81/83 | 16 | 0 | 0 |
| total | 95/120 | 94/95 | 25 | 0 | 0 |

### Every disagreement (for a manual look)

- `cord-f000` differ on total, currency; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 148127.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 148127.0}
- `cord-f001` differ on vendor, total, currency; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': 'Tous Les Jours', 'date': '', 'total': 43000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 43000.0}
- `cord-f002` differ on currency; text read: {vendor: '', date: '', total: 75000.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 75000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 75000.0}
- `cord-f003` differ on vendor; text read: {vendor: 'Kroket', date: '', total: 39600.0, currency: 'IDR', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 39600.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 39600.0}
- `cord-f004` differ on vendor, total, currency; text read: {vendor: 'S002-Kyoto Chaco Mochi', date: '', total: 28.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 50000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 50000.0}
- `cord-f006` differ on total, currency; text read: {vendor: '', date: '', total: 0.0, currency: 'USD', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 17999.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 17999.0}
- `cord-f008` differ on vendor, currency; text read: {vendor: 'SOFT STEAMED', date: '', total: 40000.0, currency: '', invoice_number: ''}; picture read: {'vendor': 'Tous Les Jours', 'date': '', 'total': 40000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 40000.0}
- `cord-f009` differ on vendor, date, total, currency, invoice_number; text read: {vendor: '-TICKET CP', date: '1970-01-01', total: 60.0, currency: 'USD', invoice_number: '901016'}; picture read: {'vendor': 'CGV', 'date': '', 'total': 60000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 60000.0}
- `cord-f010` differ on vendor, date, total, currency, invoice_number; text read: {vendor: 'TALAH UNG', date: '2023-01-01', total: 5000.0, currency: 'IDR', invoice_number: '7'}; picture read: {'vendor': '', 'date': '', 'total': 24500.0, 'currency': '', 'invoice_number': ''}; label: {'total': 24500.0}
- `cord-f011` differ on total, currency; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 23000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 23000.0}
- `cord-f012` differ on vendor, total, currency; text read: {vendor: '', date: '', total: 0.0, currency: 'USD', invoice_number: ''}; picture read: {'vendor': 'BAKMI BANGKA CHINESE FOOD', 'date': '', 'total': 138000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 138000.0}
- `cord-f013` differ on vendor, total, currency; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': 'XXI Cafe', 'date': '', 'total': 30000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 30000.0}
- `cord-f014` differ on vendor, currency; text read: {vendor: 'Choe 0 Bun', date: '', total: 22000.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 22000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 22000.0}
- `cord-f016` differ on vendor; text read: {vendor: 'Ei ATG', date: '', total: 28000.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 28000.0, 'currency': '', 'invoice_number': ''}; label: {'total': 28000.0}
- `cord-f017` differ on vendor, date, invoice_number; text read: {vendor: 'NAST ORG TERT', date: '2023-01-01', total: 334000.0, currency: 'IDR', invoice_number: 'DEBIT 8CA'}; picture read: {'vendor': 'SOLARIA', 'date': '', 'total': 334000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 334000.0}
- `cord-f018` differ on total, currency; text read: {vendor: '', date: '', total: 0.0, currency: 'USD', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 664329.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 664329.0}
- `cord-f019` differ on total, currency; text read: {vendor: '', date: '', total: 214345.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 281435.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 281435.0}
- `sroie-f020` differ on invoice_number; text read: {vendor: 'LIM SENG THO HARDWARE FRADING', date: '2018-02-09', total: 8.4, currency: 'MYR', invoice_number: 'CE 24388'}; picture read: {'vendor': 'LIM SENG THO HARDWARE TRADING', 'date': '2018-02-09', 'total': 8.4, 'currency': 'MYR', 'invoice_number': 'CS 24388'}; label: {'vendor': 'LIM SENG THO HARDWARE TRADING', 'date': '2018-02-09', 'total': 8.4}
- `sroie-f024` differ on invoice_number; text read: {vendor: 'AEON CO. (M) BHD', date: '2018-03-05', total: 81.2, currency: 'MYR', invoice_number: '20180305 1908008011'}; picture read: {'vendor': 'AEON CO. (M) BHD', 'date': '2018-03-05', 'total': 81.2, 'currency': 'MYR', 'invoice_number': '2018030510080080119'}; label: {'vendor': 'AEON CO. (M) BHD', 'date': '2018-03-05', 'total': 81.2}
- `sroie-f026` differ on vendor, date; text read: {vendor: 'TANTONGHAS BODKCENTRE (FT) SOM BHR', date: '2017-04-20', total: 4.36, currency: 'MYR', invoice_number: '29631'}; picture read: {'vendor': 'TANJONGMAS BOOKCENTRE (PJ) SDN BHD', 'date': '2017-04-02', 'total': 4.3, 'currency': 'MYR', 'invoice_number': '29631'}; label: {'vendor': 'TANJONGMAS BOOKCENTRE (PJ) SDN BHD', 'date': '2017-04-02', 'total': 4.3}
- `sroie-f027` differ on date, invoice_number; text read: {vendor: 'SAINT HEART PASTRY', date: '2018-03-26', total: 8.2, currency: 'MYR', invoice_number: 'S00254837'}; picture read: {'vendor': 'SAINT HEART PASTRY', 'date': '2018-03-25', 'total': 8.2, 'currency': 'MYR', 'invoice_number': 'CS00254837'}; label: {'vendor': 'SAINT HEART PASTRY', 'date': '2018-03-25', 'total': 8.2}
- `sroie-f028` differ on date; text read: {vendor: 'RESTORAN WAN SHENG', date: '2018-08-07', total: 4.8, currency: 'MYR', invoice_number: '1032236'}; picture read: {'vendor': 'RESTORAN WAN SHENG', 'date': '2018-03-07', 'total': 4.8, 'currency': 'MYR', 'invoice_number': '1032236'}; label: {'vendor': 'RESTORAN WAN SHENG', 'date': '2018-03-07', 'total': 4.8}
- `sroie-f029` differ on date, invoice_number; text read: {vendor: 'Gerbang Alaf Restaurants Sdn Bhd', date: '2017-01-17', total: 47.15, currency: 'MYR', invoice_number: '0017802090017'}; picture read: {'vendor': 'Gerbang Alaf Restaurants Sdn Bhd', 'date': '2017-04-30', 'total': 47.15, 'currency': 'MYR', 'invoice_number': '001780200015559'}; label: {'vendor': 'GERBANG ALAF RESTAURANTS SDN BHD', 'date': '2017-04-30', 'total': 47.15}
- `sroie-f030` differ on invoice_number; text read: {vendor: 'HENG KEE DELIGHTS BAK KUT TEH.', date: '2018-01-04', total: 42.0, currency: 'MYR', invoice_number: 'TBO11530'}; picture read: {'vendor': 'HENG KEE DELIGHTS BAK KUT TEH.', 'date': '2018-01-04', 'total': 42.0, 'currency': 'MYR', 'invoice_number': 'TB011530'}; label: {'vendor': 'HENG KEE DELIGHTS BAK KUT TEH.', 'date': '2018-01-04', 'total': 42.0}
- `sroie-f031` differ on invoice_number; text read: {vendor: 'WESTERN EASTERN STATIONERY SON. BHD', date: '2018-02-26', total: 7.42, currency: 'MYR', invoice_number: '3180203'}; picture read: {'vendor': 'WESTERN EASTERN STATIONERY SDN. BHD', 'date': '2018-02-26', 'total': 7.42, 'currency': 'MYR', 'invoice_number': '035857'}; label: {'vendor': 'WESTERN EASTERN STATIONERY SDN. BHD', 'date': '2018-02-26', 'total': 7.42}
- `sroie-f034` differ on currency, invoice_number; text read: {vendor: 'Guardian Health And Beauty', date: '2018-03-09', total: 9.95, currency: 'IDR', invoice_number: 'J2N48S75'}; picture read: {'vendor': 'Guardian Health And Beauty Sdn Bhd', 'date': '2018-03-09', 'total': 9.95, 'currency': 'MYR', 'invoice_number': '68089'}; label: {'vendor': 'GUARDIAN HEALTH AND BEAUTY SDN BHD', 'date': '2018-03-09', 'total': 9.95}
- `sroie-f036` differ on total, invoice_number; text read: {vendor: 'MR. O.1.Y. (M) SDN BHD', date: '2018-03-18', total: 7.6, currency: 'MYR', invoice_number: '3180304'}; picture read: {'vendor': 'MR. D.I.Y. (M) SDN BHD', 'date': '2018-03-18', 'total': 6.6, 'currency': 'MYR', 'invoice_number': 'R000060580'}; label: {'vendor': 'MR. D.I.Y. (M) SDN BHD', 'date': '2018-03-18', 'total': 6.6}
- `sroie-f037` differ on invoice_number; text read: {vendor: 'POPULAR BOOK CO. (M) SDN BHD', date: '2018-03-06', total: 12.15, currency: 'MYR', invoice_number: '801018043'}; picture read: {'vendor': 'POPULAR BOOK CO. (M) SDN BHD', 'date': '2018-03-06', 'total': 12.15, 'currency': 'MYR', 'invoice_number': '8010180431'}; label: {'vendor': 'POPULAR BOOK CO. (M) SDN BHD', 'date': '2018-03-06', 'total': 12.15}
- `sroie-f038` differ on invoice_number; text read: {vendor: 'PASARAYA BORONG PINTAR SDN BHD', date: '2018-03-14', total: 0.9, currency: 'MYR', invoice_number: 'CROO08955'}; picture read: {'vendor': 'PASARAYA BORONG PINTAR SDN BHD', 'date': '2018-03-14', 'total': 0.9, 'currency': 'MYR', 'invoice_number': 'CR0008955'}; label: {'vendor': 'PASARAYA BORONG PINTAR SDN BHD', 'date': '2018-03-14', 'total': 0.9}
- `sroie-f041` differ on date, total, invoice_number; text read: {vendor: '3 HENG ELECTRICAL & HARDWARE SUPPLY', date: '', total: 0.0, currency: 'MYR', invoice_number: ''}; picture read: {'vendor': 'MUN HENG ELECTRICAL & HARDWARE SUPPLY', 'date': '2018-02-01', 'total': 7.0, 'currency': 'MYR', 'invoice_number': 'CS-51762'}; label: {'vendor': 'MUN HENG ELECTRICAL & HARDWARE SUPPLY', 'date': '2018-02-01', 'total': 7.0}
- `sroie-f042` differ on vendor, invoice_number; text read: {vendor: 'Subway', date: '2018-02-14', total: 11.9, currency: 'MYR', invoice_number: '42219-0'}; picture read: {'vendor': 'URBAN IDEA SDN BHD (Subway)', 'date': '2018-02-14', 'total': 11.9, 'currency': 'MYR', 'invoice_number': '1/A-42210-138075'}; label: {'vendor': 'URBAN IDEA SDN BHD', 'date': '2018-02-14', 'total': 11.9}
- `sroie-f043` differ on invoice_number; text read: {vendor: 'GM Rack Enterprise', date: '2018-03-20', total: 160.0, currency: 'MYR', invoice_number: 'KNGO1-1032303'}; picture read: {'vendor': 'GM Rack Enterprise', 'date': '2018-03-20', 'total': 160.0, 'currency': 'MYR', 'invoice_number': 'KNG01-1032303'}; label: {'vendor': 'GM RACK ENTERPRISE', 'date': '2018-03-20', 'total': 160.0}
- `sroie-f049` differ on invoice_number; text read: {vendor: 'KEDAI PAPAN YEW CHUAN', date: '2018-03-21', total: 68.9, currency: 'MYR', invoice_number: 'CS00011074'}; picture read: {'vendor': 'KEDAI PAPAN YEW CHUAN', 'date': '2018-03-21', 'total': 68.9, 'currency': 'MYR', 'invoice_number': 'CS00011014'}; label: {'vendor': 'KEDAI PAPAN YEW CHUAN', 'date': '2018-03-21', 'total': 68.9}
- `sroie-f050` differ on invoice_number; text read: {vendor: '99 SPEED MART S/B', date: '2018-03-31', total: 4.0, currency: 'MYR', invoice_number: '18353/102/T03i1'}; picture read: {'vendor': '99 SPEED MART S/B', 'date': '2018-03-31', 'total': 4.0, 'currency': 'MYR', 'invoice_number': '18353/102/T0311'}; label: {'vendor': '99 SPEED MART S/B', 'date': '2018-03-31', 'total': 4.0}
- `sroie-f053` differ on invoice_number; text read: {vendor: 'PASARAYA BORONG PINTAR SDN BHD', date: '2018-01-30', total: 1.7, currency: 'MYR', invoice_number: 'CROO02815'}; picture read: {'vendor': 'PASARAYA BORONG PINTAR SDN BHD', 'date': '2018-01-30', 'total': 1.7, 'currency': 'MYR', 'invoice_number': 'CR0002815'}; label: {'vendor': 'PASARAYA BORONG PINTAR SDN BHD', 'date': '2018-01-30', 'total': 1.7}
- `sroie-f055` differ on total; text read: {vendor: 'MEI LET RESTAURANT', date: '2017-01-12', total: 59.95, currency: 'MYR', invoice_number: '00014603 / 10P01'}; picture read: {'vendor': 'MEI LET RESTAURANT', 'date': '2017-01-12', 'total': 59.35, 'currency': 'MYR', 'invoice_number': '00014603 / 10P01'}; label: {'vendor': 'MEI LET RESTAURANT', 'date': '2017-01-12', 'total': 59.35}
- `sroie-f057` differ on total; text read: {vendor: 'POPULAR BOOK CO. (M) SDN BHD', date: '2018-03-05', total: 32.23, currency: 'MYR', invoice_number: '1020313836'}; picture read: {'vendor': 'POPULAR BOOK CO. (M) SDN BHD', 'date': '2018-03-05', 'total': 30.5, 'currency': 'MYR', 'invoice_number': '1020313836'}; label: {'vendor': 'POPULAR BOOK CO. (M) SDN BHD', 'date': '2018-03-05', 'total': 30.5}
- `sroie-f058` differ on invoice_number; text read: {vendor: 'RESTORAN WAN SHENG', date: '2018-03-21', total: 4.8, currency: 'MYR', invoice_number: '1054260'}; picture read: {'vendor': 'RESTORAN WAN SHENG', 'date': '2018-03-21', 'total': 4.8, 'currency': 'MYR', 'invoice_number': '1054250'}; label: {'vendor': 'RESTORAN WAN SHENG', 'date': '2018-03-21', 'total': 4.8}
- `sroie-f059` differ on invoice_number; text read: {vendor: 'SYARIKAT PERNIAGAAN GIN KEE', date: '2018-01-25', total: 190.8, currency: 'MYR', invoice_number: 'ES00012944'}; picture read: {'vendor': 'SYARIKAT PERNIAGAAN GIN KEE', 'date': '2018-01-25', 'total': 190.8, 'currency': 'MYR', 'invoice_number': 'CS00012944'}; label: {'vendor': 'SYARIKAT PERNIAGAAN GIN KEE', 'date': '2018-01-25', 'total': 190.8}
- `sroie-f060` differ on invoice_number; text read: {vendor: 'PRINT EXPERT SDN BHD', date: '2018-03-19', total: 226.6, currency: 'MYR', invoice_number: 'S0000580251'}; picture read: {'vendor': 'PRINT EXPERT SDN BHD', 'date': '2018-03-19', 'total': 226.6, 'currency': 'MYR', 'invoice_number': 'SO00050251'}; label: {'vendor': 'PRINT EXPERT SDN BHD', 'date': '2018-03-19', 'total': 226.6}
- `sroie-f061` differ on invoice_number; text read: {vendor: 'SATU KAMPUNG ENTERPRISE SON BHD', date: '2014-01-13', total: 20.0, currency: 'MYR', invoice_number: 'CS60039038'}; picture read: {'vendor': 'SATU KAMPUNG ENTERPRISE SDN BHD', 'date': '2014-01-13', 'total': 20.0, 'currency': 'MYR', 'invoice_number': 'CS00039038'}; label: {'vendor': 'SATU KAMPUNG ENTERPRISE SDN BHD', 'date': '2018-01-13', 'total': 20.0}
- `sroie-f062` differ on invoice_number; text read: {vendor: 'MR. D.I.Y. (KUCHAI) SDN BHD', date: '2018-03-19', total: 11.9, currency: 'MYR', invoice_number: 'R000128969'}; picture read: {'vendor': 'MR. D.I.Y. (KUCHAI) SDN BHD', 'date': '2018-03-19', 'total': 11.9, 'currency': 'MYR', 'invoice_number': 'R000129969'}; label: {'vendor': 'MR. D. I. Y. (KUCHAI) SDN BHD', 'date': '2018-03-19', 'total': 11.9}
- `sroie-f064` differ on invoice_number; text read: {vendor: 'AA PHARMACY', date: '2018-01-29', total: 46.2, currency: 'MYR', invoice_number: 'C500123488'}; picture read: {'vendor': 'AA PHARMACY', 'date': '2018-01-29', 'total': 46.2, 'currency': 'MYR', 'invoice_number': 'C500123688'}; label: {'vendor': 'AA PHARMACY', 'date': '2018-01-29', 'total': 46.2}
- `sroie-f065` differ on invoice_number; text read: {vendor: 'PREMIO STATIONERY SDN BHD', date: '2018-03-20', total: 13.4, currency: 'MYR', invoice_number: '$$3-154439'}; picture read: {'vendor': 'PREMIO STATIONERY SDN BHD', 'date': '2018-03-20', 'total': 13.4, 'currency': 'MYR', 'invoice_number': 'SS3-154439'}; label: {'vendor': 'PREMIO STATIONERY SDN BHD', 'date': '2018-03-20', 'total': 13.4}
- `sroie-f068` differ on invoice_number; text read: {vendor: 'CPI ROCKU SCN. BHD.', date: '2018-02-19', total: 181.55, currency: 'MYR', invoice_number: '7001 A063975'}; picture read: {'vendor': 'CPI ROCKU SDN. BHD.', 'date': '2018-02-19', 'total': 181.55, 'currency': 'MYR', 'invoice_number': '063975'}; label: {'vendor': 'CPI ROCKU SDN. BHD.', 'date': '2018-02-19', 'total': 181.55}
- `sroie-f069` differ on invoice_number; text read: {vendor: 'GREEN LANE PHARMACY SIN BHD', date: '2018-08-01', total: 34.8, currency: 'MYR', invoice_number: '18-201641'}; picture read: {'vendor': 'GREEN LANE PHARMACY SDN BHD', 'date': '2018-08-01', 'total': 34.8, 'currency': 'MYR', 'invoice_number': '18-001641'}; label: {'vendor': 'GREEN LANE PHARMACY SDN BHD', 'date': '2018-08-01', 'total': 34.8}
- `sroie-f070` differ on invoice_number; text read: {vendor: 'KEDAI BUKU NEW ACHEIVERS', date: '2017-12-28', total: 38.15, currency: 'MYR', invoice_number: '_CS00310146'}; picture read: {'vendor': 'KEDAI BUKU NEW ACHEIVERS', 'date': '2017-12-28', 'total': 38.15, 'currency': 'MYR', 'invoice_number': 'CS00310146'}; label: {'vendor': 'KEDAI BUKU NEW ACHEIVERS', 'date': '2017-12-28', 'total': 38.15}
- `sroie-f071` differ on vendor; text read: {vendor: 'RESTAURANT JIAWEI', date: '2018-02-23', total: 110.0, currency: 'MYR', invoice_number: '8884'}; picture read: {'vendor': 'RESTAURANT JIAWEI JIAWEI HOUSE', 'date': '2018-02-23', 'total': 110.0, 'currency': 'MYR', 'invoice_number': '8884'}; label: {'vendor': 'RESTAURANT JIAWEI JIAWEI HOUSE', 'date': '2018-02-23', 'total': 110.0}
- `sroie-f073` differ on date; text read: {vendor: 'HUGO TRADING SDN BHD', date: '2018-01-19', total: 40.8, currency: 'MYR', invoice_number: 'C2050063'}; picture read: {'vendor': 'HUGO TRADING SDN BHD', 'date': '2018-01-13', 'total': 40.8, 'currency': 'MYR', 'invoice_number': 'C2050063'}; label: {'vendor': 'HUGO TRADING SDN BHD', 'date': '2018-01-13', 'total': 40.8}
- `sroie-f077` differ on vendor, date, total, currency, invoice_number; text read: {vendor: '', date: '', total: 0.0, currency: 'USD', invoice_number: ''}; picture read: {'vendor': "KING'S CONFECTIONERY S/B", 'date': '2017-05-21', 'total': 27.5, 'currency': 'MYR', 'invoice_number': 'KJ130674721'}; label: {'vendor': "KING'S CONFECTIONERY S/B", 'date': '2017-05-21', 'total': 27.5}
- `sroie-f080` differ on invoice_number; text read: {vendor: 'Segi Cash & Carry Sdn. Bhd.', date: '2018-03-12', total: 145.1, currency: 'MYR', invoice_number: 'S1PtL'}; picture read: {'vendor': 'Segi Cash & Carry Sdn. Bhd.', 'date': '2018-03-12', 'total': 145.1, 'currency': 'MYR', 'invoice_number': '31911'}; label: {'vendor': 'SEGI CASH & CARRY SDN. BHD.', 'date': '2018-03-12', 'total': 145.1}
- `sroie-f081` differ on invoice_number; text read: {vendor: 'PASARAYA BORONG PINTAR SDN BHD', date: '2018-02-14', total: 1.45, currency: 'MYR', invoice_number: 'CROO051 40'}; picture read: {'vendor': 'PASARAYA BORONG PINTAR SDN BHD', 'date': '2018-02-14', 'total': 1.45, 'currency': 'MYR', 'invoice_number': 'CR0005140'}; label: {'vendor': 'PASARAYA BORONG PINTAR SDN BHD', 'date': '2018-02-14', 'total': 1.45}
- `sroie-f082` differ on date, invoice_number; text read: {vendor: 'KEDAI PAPAN YEW CHUAN', date: '2078-03-21', total: 144.16, currency: 'MYR', invoice_number: 'CS000T1043'}; picture read: {'vendor': 'KEDAI PAPAN YEW CHUAN', 'date': '2018-03-21', 'total': 144.16, 'currency': 'MYR', 'invoice_number': 'CS00011043'}; label: {'vendor': 'KEDAI PAPAN YEW CHUAN', 'date': '2018-03-21', 'total': 144.16}
- `sroie-f083` differ on invoice_number; text read: {vendor: 'SYARIKAT PERNIAGAAN GIN KEE', date: '2018-02-01', total: 36.04, currency: 'MYR', invoice_number: '€S800013076'}; picture read: {'vendor': 'SYARIKAT PERNIAGAAN GIN KEE', 'date': '2018-02-01', 'total': 36.04, 'currency': 'MYR', 'invoice_number': 'CS00013076'}; label: {'vendor': 'SYARIKAT PERNIAGAAN GIN KEE', 'date': '2018-02-01', 'total': 36.04}
- `sroie-f086` differ on invoice_number; text read: {vendor: 'EL LET RESTAURANT', date: '2017-02-03', total: 68.9, currency: 'MYR', invoice_number: '00015258 / 10PO01'}; picture read: {'vendor': 'MEI LET RESTAURANT', 'date': '2017-02-03', 'total': 68.9, 'currency': 'MYR', 'invoice_number': '00015258 / 10P01'}; label: {'vendor': 'MEI LET RESTAURANT', 'date': '2017-02-03', 'total': 68.9}
- `sroie-f087` differ on vendor, date, total, currency, invoice_number; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': 'SWC ENTERPRISE SDN BHD', 'date': '2018-03-06', 'total': 4.0, 'currency': 'MYR', 'invoice_number': '0100122617'}; label: {'vendor': 'SWC ENTERPRISE SDN BHD', 'date': '2018-03-06', 'total': 4.0}
- `sroie-f088` differ on date; text read: {vendor: 'HON HWA HARDWARE TRADING', date: '2017-12-06', total: 5.0, currency: 'MYR', invoice_number: '66549'}; picture read: {'vendor': 'HON HWA HARDWARE TRADING', 'date': '2017-01-05', 'total': 5.0, 'currency': 'MYR', 'invoice_number': '66549'}; label: {'vendor': 'HON HWA HARDWARE TRADING', 'date': '2017-01-05', 'total': 5.0}
- `sroie-f089` differ on date, invoice_number; text read: {vendor: '99 SPEED MART', date: '2018-06-28', total: 98.9, currency: 'MYR', invoice_number: '18291/102/T0386'}; picture read: {'vendor': '99 SPEED MART S/B', 'date': '2018-01-28', 'total': 98.9, 'currency': 'MYR', 'invoice_number': '18291/102/T0380'}; label: {'vendor': '99 SPEED MART S/B', 'date': '2018-01-28', 'total': 98.9}
- `sroie-f092` differ on vendor, date, total, currency, invoice_number; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': 'Seni Cash & Carry Sdn. Bhd.', 'date': '2017-05-11', 'total': 83.55, 'currency': 'MYR', 'invoice_number': '05/sd400827/36805'}; label: {'vendor': 'SEGI CASH & CARRY SDN. BHD.', 'date': '2017-05-11', 'total': 83.55}
- `sroie-f093` differ on invoice_number; text read: {vendor: 'TS TOOLS HARDWARE & RACHIRERT SOR GED', date: '2018-03-21', total: 7.4, currency: 'MYR', invoice_number: 'CSMO032254'}; picture read: {'vendor': 'TS TOOLS HARDWARE & MACHINERY SDN BHD', 'date': '2018-03-21', 'total': 7.4, 'currency': 'MYR', 'invoice_number': 'CS00032256'}; label: {'vendor': 'TS TOOLS HARDWARE & MACHINERY SDN BHD', 'date': '2018-03-21', 'total': 7.4}
- `sroie-f094` differ on vendor, date, total, currency, invoice_number; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': 'SEN LEE HEONG RESTAURANT', 'date': '2018-01-12', 'total': 77.4, 'currency': 'MYR', 'invoice_number': '11372'}; label: {'vendor': 'SEN LEE HEONG RESTAURANT', 'date': '2018-01-12', 'total': 77.4}
- `sroie-f095` differ on total, invoice_number; text read: {vendor: 'POTTERS GARDEN SDN BHD', date: '2018-01-04', total: 30.8, currency: 'MYR', invoice_number: 'G/OO0002268'}; picture read: {'vendor': 'POTTERS GARDEN SDN BHD', 'date': '2018-01-04', 'total': 39.8, 'currency': 'MYR', 'invoice_number': 'G/00002268'}; label: {'vendor': 'POTTERS GARDEN SDN BHD', 'date': '2018-01-04', 'total': 39.8}
- `sroie-f096` differ on vendor, date, total, invoice_number; text read: {vendor: 'YONG CEN UF PRISE', date: '2020-02-17', total: 16.1, currency: 'MYR', invoice_number: 'Gsn06e74ge'}; picture read: {'vendor': 'YONG CEN ENTERPRISE', 'date': '2017-02-11', 'total': 19.1, 'currency': 'MYR', 'invoice_number': 'GS00027488'}; label: {'vendor': 'YONG CEN ENTERPRISE', 'date': '2017-02-11', 'total': 19.1}
- `sroie-f099` differ on total; text read: {vendor: 'KOH SENG HARDWARE', date: '2017-12-04', total: 6438.0, currency: 'MYR', invoice_number: 'CS00042153'}; picture read: {'vendor': 'KOH SENG HARDWARE', 'date': '2017-12-04', 'total': 848.0, 'currency': 'MYR', 'invoice_number': 'CS00042153'}; label: {'vendor': 'KOH SENG HARDWARE', 'date': '2017-12-04', 'total': 848.0}
- `sroie-f101` differ on total; text read: {vendor: 'Dream Arts', date: '2018-03-29', total: 15.9, currency: 'MYR', invoice_number: 'T02035040'}; picture read: {'vendor': 'Dream Arts', 'date': '2018-03-29', 'total': 15.0, 'currency': 'MYR', 'invoice_number': 'T02035040'}; label: {'vendor': 'DREAM ARTS', 'date': '2018-03-29', 'total': 15.0}
- `sroie-f102` differ on total; text read: {vendor: 'TANJONGHAS BOOKCENTRE (PJ) SDN BHD', date: '2017-03-17', total: 62.88, currency: 'MYR', invoice_number: '28544'}; picture read: {'vendor': 'TANJONGMAS BOOKCENTRE (PJ) SDN BHD', 'date': '2017-03-17', 'total': 62.0, 'currency': 'MYR', 'invoice_number': '28544'}; label: {'vendor': 'TANJONGMAS BOOKCENTRE (PJ) SDN BHD', 'date': '2017-03-17', 'total': 62.0}
- `sroie-f104` differ on date, total; text read: {vendor: 'FIVE STAR CASH & CARRY', date: '2023-01-01', total: 54.9, currency: 'MYR', invoice_number: '00519738'}; picture read: {'vendor': 'FIVE STAR CASH & CARRY', 'date': '2017-01-05', 'total': 90.0, 'currency': 'MYR', 'invoice_number': '00519738'}; label: {'vendor': 'FIVE STAR CASH & CARRY', 'date': '2017-01-05', 'total': 90.0}
- `sroie-f105` differ on invoice_number; text read: {vendor: 'AMANO MALAYSIA SON BHD', date: '2017-04-30', total: 1.0, currency: 'MYR', invoice_number: '00023004 17000134'}; picture read: {'vendor': 'AMANO MALAYSIA SDN BHD', 'date': '2017-04-30', 'total': 1.0, 'currency': 'MYR', 'invoice_number': '0002300417000134'}; label: {'vendor': 'AMANO MALAYSIA SDN BHD', 'date': '2017-04-30', 'total': 1.0}
- `sroie-f110` differ on invoice_number; text read: {vendor: 'FLORISM DE ART', date: '2018-01-14', total: 750.0, currency: 'MYR', invoice_number: '101005445'}; picture read: {'vendor': 'FLORISM DE ART', 'date': '2018-01-14', 'total': 750.0, 'currency': 'MYR', 'invoice_number': 'T01005445'}; label: {'vendor': 'FLORISM DE ART', 'date': '2018-01-14', 'total': 750.0}
- `sroie-f111` differ on invoice_number; text read: {vendor: 'VIVOPAC MARKETING SDN BHD', date: '2017-09-13', total: 52.45, currency: 'MYR', invoice_number: 'C$11567459'}; picture read: {'vendor': 'VIVOPAC MARKETING SDN BHD', 'date': '2017-09-13', 'total': 52.45, 'currency': 'MYR', 'invoice_number': 'CS11567459'}; label: {'vendor': 'VIVOPAC MARKETING SDN BHD', 'date': '2017-09-13', 'total': 52.45}
- `sroie-f113` differ on invoice_number; text read: {vendor: 'TSH POWER HARDWARE TRADING', date: '2017-09-12', total: 24.5, currency: 'MYR', invoice_number: '41502'}; picture read: {'vendor': 'TSH POWER HARDWARE TRADING', 'date': '2017-09-12', 'total': 24.5, 'currency': 'MYR', 'invoice_number': '01-144366'}; label: {'vendor': 'TSH POWER HARDWARE TRADING', 'date': '2017-09-12', 'total': 24.5}
- `sroie-f114` differ on invoice_number; text read: {vendor: 'SEMBOYAN TEGAS SDN BHD', date: '2018-03-06', total: 27.0, currency: 'MYR', invoice_number: 'SY9148'}; picture read: {'vendor': 'SEMBOYAN TEGAS SDN BHD', 'date': '2018-03-06', 'total': 27.0, 'currency': 'MYR', 'invoice_number': '549146'}; label: {'vendor': 'SEMBOYAN TEGAS SDN BHD', 'date': '2018-03-06', 'total': 27.0}
- `sroie-f115` differ on invoice_number; text read: {vendor: 'SYARIKAT PERNIAGAAN GIN KEE', date: '2018-02-02', total: 94.13, currency: 'MYR', invoice_number: '00013104'}; picture read: {'vendor': 'SYARIKAT PERNIAGAAN GIN KEE', 'date': '2018-02-02', 'total': 94.13, 'currency': 'MYR', 'invoice_number': 'CS00013104'}; label: {'vendor': 'SYARIKAT PERNIAGAAN GIN KEE', 'date': '2018-02-02', 'total': 94.13}
- `sroie-f118` differ on date; text read: {vendor: 'KEDS PAN YEW CH JAN', date: '2018-03-03', total: 312.7, currency: 'MYR', invoice_number: 'CS00010612'}; picture read: {'vendor': 'KEDAI PAPAN YEW CHUAN', 'date': '2018-03-08', 'total': 312.7, 'currency': 'MYR', 'invoice_number': 'CS00010612'}; label: {'vendor': 'KEDA PAPAN YEW CHJAN', 'date': '2018-03-08', 'total': 312.7}
- `sroie-f119` differ on invoice_number; text read: {vendor: 'AMANO MALAYSIA SON BHD', date: '2017-04-30', total: 3.0, currency: 'MYR', invoice_number: '00023004 17000148'}; picture read: {'vendor': 'AMANO MALAYSIA SDN BHD', 'date': '2017-04-30', 'total': 3.0, 'currency': 'MYR', 'invoice_number': '0002300417000148'}; label: {'vendor': 'AMANO MALAYSIA SDN BHD', 'date': '2017-04-30', 'total': 3.0}

## Speed and cost

- Latency p50 35.9s, p95 42.1s (includes free-tier throttling, so it is not production latency)
- Total cost: $0.7294

## Approved but wrong (look at these first)

- `sroie-f039`: wrong total; got {'vendor': 'IMAGE PRINTEC (M) SDN BHD', 'date': '2018-02-23', 'total': 7.65, 'currency': 'MYR', 'invoice_number': '61967'}, expected {'vendor': 'IMAGE PRINTEC (M) SDN BHD', 'date': '2018-02-23', 'total': 7.2}
- `sroie-f109`: wrong vendor; got {'vendor': 'JUWITA WEDDINGS', 'date': '2018-02-28', 'total': 4.1, 'currency': 'MYR', 'invoice_number': 'RCP180228-0101-77106'}, expected {'vendor': 'SAYANG YOU STATION SDN BHD', 'date': '2018-02-28', 'total': 4.1}
- `sroie-f116`: wrong date; got {'vendor': 'BIRU PETROLEUM', 'date': '2016-11-07', 'total': 6.4, 'currency': 'MYR', 'invoice_number': '01000206618'}, expected {'vendor': 'BIRU PETROLEUM', 'date': '2016-11-11', 'total': 6.4}

## Limits

- CORD receipts are Indonesian and carry no currency symbol, so the currency check sends many to review by design.
- Thousands separators ('60.000') are a known trap; wrong totals there are real findings.
- Single run, one model, small sample: treat as indicative, not as a benchmark.
