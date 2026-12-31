# Real-data results (public documents)

- Documents: **47** (cord: 15, invoice: 7, sroie: 25)
- Reading mode: `image`
- Model: `gemini-3.5-flash-lite`
- Sources: CORD v2 (CC BY 4.0), SROIE 2019, RVL-CDIP invoices labelled by hand.
- Small sample, so every percentage has a wide margin of error.

## Field accuracy (only fields that have a label)

| Field | Correct | Notes |
|---|---|---|
| vendor | 100.0% (32/32) | SROIE and hand-labelled invoices (CORD has no store names) |
| date | 96.6% (28/29) | SROIE and hand-labelled invoices (CORD has no dates) |
| total | 97.9% (46/47) | all sources |
| currency | 100.0% (5/5) |  |
| invoice_number | 83.3% (5/6) |  |

## Routing (the number that matters in real use)

- Every labelled field right: 95.7% (45/47)
- Auto-approved: 23.4% (11/47)
- **Auto-approved but wrong: 0.0% (0/11)**
- Sent to review: 76.6% (36/47)
- Crashed: 0

## Documents with no validation errors (does the confidence gate separate right from wrong?)

| Document | Status | All fields right | Lowest confidence | Lowest field |
|---|---|---|---|---|
| sroie-015 | approved | yes | 0.91 | line_items |
| sroie-016 | approved | yes | 0.91 | line_items |
| sroie-017 | approved | yes | 0.86 | currency |
| sroie-018 | approved | yes | 0.86 | currency |
| sroie-021 | needs_review | yes | 0.81 | currency |
| sroie-027 | approved | yes | 0.91 | vendor |
| sroie-032 | approved | yes | 0.96 | vendor |
| sroie-033 | approved | yes | 0.86 | currency |
| sroie-034 | needs_review | yes | 0.76 | currency |
| sroie-035 | approved | yes | 0.86 | currency |
| sroie-037 | needs_review | yes | 0.76 | currency |
| sroie-038 | approved | yes | 0.86 | currency |
| invoice-041 | approved | yes | 0.86 | currency |
| invoice-042 | needs_review | NO | 0.76 | date |
| invoice-045 | approved | yes | 0.86 | currency |

## Text read vs picture read (final answer = picture read)

Documents with both reads: **47**. A field is compared only where a label exists.

| Field | Reads agree | Agree and right | Disagree: picture right | Disagree: text right | Disagree: both wrong |
|---|---|---|---|---|---|
| vendor | 27/32 | 27/27 | 5 | 0 | 0 |
| date | 18/29 | 18/18 | 10 | 0 | 1 |
| total | 30/47 | 30/30 | 16 | 0 | 1 |
| currency | 4/5 | 4/4 | 1 | 0 | 0 |
| invoice_number | 2/6 | 2/2 | 3 | 0 | 1 |

### Every disagreement (for a manual look)

- `cord-000` differ on vendor, total, currency; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': 'KFC', 'date': '', 'total': 16500.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 16500.0}
- `cord-001` differ on total; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 365000.0, 'currency': '', 'invoice_number': ''}; label: {'total': 365000.0}
- `cord-002` differ on vendor, date, invoice_number; text read: {vendor: 'BAKSO BNGKS', date: 'null', total: 21000.0, currency: 'IDR', invoice_number: 'null'}; picture read: {'vendor': '', 'date': '2019-08-06', 'total': 21000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 21000.0}
- `cord-003` differ on total, currency; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 13000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 13000.0}
- `cord-004` differ on vendor, total, currency; text read: {vendor: 'SuperPrice Cauburey', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': 'Daepes', 'date': '', 'total': 19500.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 19500.0}
- `cord-005` differ on total, currency; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 91000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 91000.0}
- `cord-006` differ on vendor, invoice_number; text read: {vendor: 'UDANG RE 2', date: '', total: 1565938.0, currency: 'IDR', invoice_number: 'DU 1,565,938'}; picture read: {'vendor': '', 'date': '', 'total': 1565938.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 1565938.0}
- `cord-007` differ on vendor, total, currency; text read: {vendor: '', date: '', total: 0.0, currency: 'USD', invoice_number: ''}; picture read: {'vendor': 'XXI Café', 'date': '', 'total': 63000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 63000.0}
- `cord-008` differ on total, currency; text read: {vendor: '', date: '', total: 30.0, currency: '', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 30000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 30000.0}
- `cord-009` differ on vendor, total, invoice_number; text read: {vendor: 'Ann', date: '', total: 22.0, currency: '', invoice_number: '4001'}; picture read: {'vendor': '', 'date': '', 'total': 22000.0, 'currency': '', 'invoice_number': ''}; label: {'total': 22000.0}
- `cord-010` differ on vendor, invoice_number; text read: {vendor: 'CINNAMON SUGAR', date: '', total: 17000.0, currency: 'IDR', invoice_number: '7 xinliz 000'}; picture read: {'vendor': "Auntie Anne's", 'date': '', 'total': 17000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 17000.0}
- `cord-012` differ on total, currency; text read: {vendor: '', date: '', total: 0.0, currency: 'USD', invoice_number: ''}; picture read: {'vendor': '', 'date': '', 'total': 8999.0, 'currency': '', 'invoice_number': ''}; label: {'total': 8999.0}
- `cord-013` differ on vendor, total, currency; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': "D'Crepes", 'date': '', 'total': 17500.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 17500.0}
- `cord-014` differ on vendor, date, total, currency, invoice_number; text read: {vendor: 'Mike & Ike Original', date: '2023-01-01', total: 0.0, currency: 'USD', invoice_number: 'CHANGED'}; picture read: {'vendor': 'XXI Cafe', 'date': '', 'total': 88000.0, 'currency': 'IDR', 'invoice_number': ''}; label: {'total': 88000.0}
- `sroie-015` differ on invoice_number; text read: {vendor: 'LIGHTROOM GALLERY SDN BHD', date: '2017-11-20', total: 278.8, currency: 'MYR', invoice_number: 'LCNO0212'}; picture read: {'vendor': 'LIGHTROOM GALLERY SDN BHD', 'date': '2017-11-20', 'total': 278.8, 'currency': 'MYR', 'invoice_number': 'LCN00212'}; label: {'vendor': 'LIGHTROOM GALLERY SDN BHD', 'date': '2017-11-20', 'total': 278.8}
- `sroie-016` differ on invoice_number; text read: {vendor: 'LIGHTROOM GALLERY SDN BHD', date: '2017-11-20', total: 278.8, currency: 'MYR', invoice_number: 'LCNO0212'}; picture read: {'vendor': 'LIGHTROOM GALLERY SDN BHD', 'date': '2017-11-20', 'total': 278.8, 'currency': 'MYR', 'invoice_number': 'LCN00212'}; label: {'vendor': 'LIGHTROOM GALLERY SDN BHD', 'date': '2017-11-20', 'total': 278.8}
- `sroie-017` differ on date, invoice_number; text read: {vendor: 'SIN LIANHAP SDN BHD', date: '2018-02-08', total: 7.3, currency: 'MYR', invoice_number: '+ 0003939'}; picture read: {'vendor': 'SIN LIANHAP SDN BHD', 'date': '2018-02-05', 'total': 7.3, 'currency': 'MYR', 'invoice_number': 'H0003939'}; label: {'vendor': 'SIN LIANHAP SDN BHD', 'date': '2018-02-05', 'total': 7.3}
- `sroie-019` differ on invoice_number; text read: {vendor: 'BENS INDEPENDENT GROCER SDN. BHD', date: '2018-03-09', total: 133.7, currency: 'MYR', invoice_number: 'BATO1201803090220'}; picture read: {'vendor': 'BENS INDEPENDENT GROCER SDN. BHD', 'date': '2018-03-09', 'total': 133.7, 'currency': 'MYR', 'invoice_number': 'BAT01201803090220'}; label: {'vendor': 'BENS INDEPENDENT GROCER SDN. BHD', 'date': '2018-03-09', 'total': 133.7}
- `sroie-020` differ on date, invoice_number; text read: {vendor: 'PASAR MINI JIW SENG', date: '', total: 33.8, currency: 'MYR', invoice_number: ''}; picture read: {'vendor': 'PASAR MINI JIN SENG', 'date': '2018-03-03', 'total': 33.8, 'currency': 'MYR', 'invoice_number': '001-1541798'}; label: {'vendor': 'PASAR MINI JIN SENG', 'date': '2018-03-03', 'total': 33.8}
- `sroie-021` differ on currency; text read: {vendor: 'UNIHAKKA INTERNATIONAL SDN BHD', date: '2018-03-20', total: 6.6, currency: 'USD', invoice_number: 'OR18032002170471'}; picture read: {'vendor': 'UNIHAKKA INTERNATIONAL SDN BHD', 'date': '2018-03-20', 'total': 6.6, 'currency': 'MYR', 'invoice_number': 'OR18032002170471'}; label: {'vendor': 'UNIHAKKA INTERNATIONAL SDN BHD', 'date': '2018-03-20', 'total': 6.6}
- `sroie-022` differ on vendor, date, currency; text read: {vendor: '', date: '2018-03-16', total: 127.2, currency: '', invoice_number: 'CS1803/28617'}; picture read: {'vendor': 'TEO HENG STATIONERY & BOOKS', 'date': '2018-03-15', 'total': 127.2, 'currency': 'MYR', 'invoice_number': 'CS1803/28617'}; label: {'vendor': 'TEO HENG STATIONERY & BOOKS', 'date': '2018-03-15', 'total': 127.2}
- `sroie-023` differ on invoice_number; text read: {vendor: 'YONG TAT HARDWARE TRADING', date: '2018-03-13', total: 72.0, currency: 'MYR', invoice_number: 'CS0C03S862'}; picture read: {'vendor': 'YONG TAT HARDWARE TRADING', 'date': '2018-03-13', 'total': 72.0, 'currency': 'MYR', 'invoice_number': 'CS00035862'}; label: {'vendor': 'YONG TAT HARDWARE TRADING', 'date': '2018-03-13', 'total': 72.0}
- `sroie-024` differ on vendor; text read: {vendor: "TONY ROMA'S AEON TEBRAU CITY", date: '2019-03-03', total: 269.4, currency: 'MYR', invoice_number: '65991'}; picture read: {'vendor': 'GRAND COMPANIONS SDN BHD', 'date': '2019-03-03', 'total': 269.4, 'currency': 'MYR', 'invoice_number': '65991'}; label: {'vendor': 'GRAND COMPANIONS SDN BHD', 'total': 269.4}
- `sroie-025` differ on invoice_number; text read: {vendor: 'UROKO JAPANESE CUISINE SDN BHD', date: '2018-03-20', total: 53.0, currency: 'MYR', invoice_number: 'O1H-25029'}; picture read: {'vendor': 'UROKO JAPANESE CUISINE SDN BHD', 'date': '2018-03-20', 'total': 53.0, 'currency': 'MYR', 'invoice_number': '01H-25029'}; label: {'vendor': 'UROKO JAPANESE CUISINE SDN BHD', 'date': '2018-03-20', 'total': 53.0}
- `sroie-026` differ on date, total, invoice_number; text read: {vendor: 'PEED NART S/B', date: '2023-01-01', total: 160.3, currency: 'MYR', invoice_number: '10222/202/T0341'}; picture read: {'vendor': '99 SPEED MART S/B', 'date': '2017-11-20', 'total': 169.8, 'currency': 'MYR', 'invoice_number': '10222/102/T0341'}; label: {'vendor': '99 SPEED MART S/B', 'date': '2017-11-20', 'total': 169.8}
- `sroie-027` differ on date, invoice_number; text read: {vendor: 'SECURE PARKING CORPORATION S/B', date: '2023-03-23', total: 1.0, currency: 'MYR', invoice_number: '1235097'}; picture read: {'vendor': 'SECURE PARKING CORPORATION S/B', 'date': '2018-03-23', 'total': 1.0, 'currency': 'MYR', 'invoice_number': 'K0131800235697'}; label: {'vendor': 'SECURE PARKING CORPORATION S/B', 'total': 1.0}
- `sroie-030` differ on invoice_number; text read: {vendor: 'F&P PHARMACY', date: '2018-03-02', total: 31.9, currency: 'MYR', invoice_number: 'S001 10840'}; picture read: {'vendor': 'F&P PHARMACY', 'date': '2018-03-02', 'total': 31.9, 'currency': 'MYR', 'invoice_number': 'CS00110840'}; label: {'vendor': 'F&P PHARMACY', 'date': '2018-03-02', 'total': 31.9}
- `sroie-031` differ on total, invoice_number; text read: {vendor: 'CONTENT O', date: '2018-03-20', total: 17.8, currency: 'MYR', invoice_number: '000000#001A28'}; picture read: {'vendor': 'CONTENTO', 'date': '2018-03-20', 'total': 21.6, 'currency': 'MYR', 'invoice_number': '000000#001429'}; label: {'vendor': 'CONTENTO', 'date': '2018-03-20', 'total': 21.6}
- `sroie-033` differ on currency; text read: {vendor: 'UNIHAKKA INTERNATIONAL SDN BHD', date: '2018-03-26', total: 8.2, currency: 'USD', invoice_number: 'OR18032602170324'}; picture read: {'vendor': 'UNIHAKKA INTERNATIONAL SDN BHD', 'date': '2018-03-26', 'total': 8.2, 'currency': 'SGD', 'invoice_number': 'OR18032602170324'}; label: {'vendor': 'UNIHAKKA INTERNATIONAL SDN BHD', 'date': '2018-03-26', 'total': 8.2}
- `sroie-034` differ on total; text read: {vendor: 'OJC MARKETING SDN BHD', date: '2019-01-15', total: 0.0, currency: 'MYR', invoice_number: 'PEGIV-1030765'}; picture read: {'vendor': 'OJC MARKETING SDN BHD', 'date': '2019-01-15', 'total': 193.0, 'currency': 'MYR', 'invoice_number': 'PEGIV-1030765'}; label: {'vendor': 'OJC MARKETING SDN BHD', 'date': '2019-01-15', 'total': 193.0}
- `sroie-037` differ on date, invoice_number; text read: {vendor: 'SWC ENTERPRISE SDN BHD', date: '2018-01-22', total: 4.2, currency: 'MYR', invoice_number: '0100036263'}; picture read: {'vendor': 'SWC ENTERPRISE SDN BHD', 'date': '2018-01-02', 'total': 4.2, 'currency': 'MYR', 'invoice_number': '0100036262'}; label: {'vendor': 'SWC ENTERPRISE SDN BHD', 'date': '2018-01-02', 'total': 4.2}
- `sroie-038` differ on date, invoice_number; text read: {vendor: 'PERNIAGAAN ZHENG HU', date: '2078-02-09', total: 436.2, currency: 'MYR', invoice_number: ''}; picture read: {'vendor': 'PERNIAGAAN ZHENG HUI', 'date': '2018-02-09', 'total': 436.2, 'currency': 'MYR', 'invoice_number': 'CS00082258'}; label: {'vendor': 'PERNIAGAAN ZHENG HUI', 'date': '2018-02-09', 'total': 436.2}
- `invoice-040` differ on date, total, invoice_number; text read: {vendor: 'BrankKam INC.', date: '1988-05-01', total: 15503.42, currency: 'USD', invoice_number: '800898'}; picture read: {'vendor': 'Branham, INC.', 'date': '1988-06-10', 'total': 1345.76, 'currency': 'USD', 'invoice_number': 'E800896'}; label: {'vendor': 'Branham, Inc.', 'invoice_number': 'E800896', 'date': '1988-06-10', 'total': 1345.76}
- `invoice-042` differ on vendor, date, total, currency, invoice_number; text read: {vendor: '', date: '', total: 0.0, currency: '', invoice_number: ''}; picture read: {'vendor': 'MICROBIOLOGICAL ASSOCIATES', 'date': '1986-03-07', 'total': 5000.0, 'currency': 'USD', 'invoice_number': '3567003'}; label: {'vendor': 'Microbiological Associates', 'invoice_number': '3567003', 'date': '1986-07-03', 'currency': 'USD', 'total': 5000.0}
- `invoice-043` differ on vendor, date, invoice_number; text read: {vendor: 'CAROLINA CIGARETTE COMPANY', date: '1995-01-31', total: 60000.0, currency: 'CZK', invoice_number: '81296'}; picture read: {'vendor': 'CREATIVE COMMUNICATIONS, spol. s r.o.', 'date': '1995-01-09', 'total': 60000.0, 'currency': 'CZK', 'invoice_number': ''}; label: {'vendor': 'Creative Communications, spol. s r.o.', 'date': '1995-01-09', 'currency': 'CZK', 'total': 60000.0}
- `invoice-044` differ on vendor, date, total, invoice_number; text read: {vendor: 'Newsweek', date: '1986-12-05', total: 482.75, currency: 'USD', invoice_number: '73-52'}; picture read: {'vendor': 'Newsweek INCORPORATED', 'date': '1986-01-13', 'total': 3810.97, 'currency': 'USD', 'invoice_number': '31.10'}; label: {'vendor': 'Newsweek Incorporated', 'invoice_number': '3110', 'date': '1986-01-13', 'total': 3888.75}
- `invoice-045` differ on date; text read: {vendor: 'UNIVERSITY OF CALIFORNIA, DAVIS', date: '2007-11-18', total: 49710.15, currency: 'USD', invoice_number: '59280-1'}; picture read: {'vendor': 'UNIVERSITY OF CALIFORNIA, DAVIS', 'date': '2001-10-22', 'total': 49710.15, 'currency': 'USD', 'invoice_number': '59280-1'}; label: {'vendor': 'University of California, Davis', 'invoice_number': '59280-1', 'date': '2001-10-22', 'currency': 'USD', 'total': 49710.15}
- `invoice-046` differ on invoice_number; text read: {vendor: 'INBIFO, Institut far biologische Forschung GmbH', date: '1975-06-30', total: 31496.0, currency: 'DEM', invoice_number: '16. Teilrechnung'}; picture read: {'vendor': 'INBIFO Institut für biologische Forschung GmbH', 'date': '1975-06-30', 'total': 31496.0, 'currency': 'DEM', 'invoice_number': '75052'}; label: {'vendor': 'INBIFO Institut für biologische Forschung GmbH', 'invoice_number': '75052', 'date': '1975-06-30', 'currency': 'DEM', 'total': 31496.0}

## Speed and cost

- Latency p50 36.0s, p95 42.3s (includes free-tier throttling, so it is not production latency)
- Total cost: $0.2745

## Limits

- CORD receipts are Indonesian and carry no currency symbol, so the currency check sends many to review by design.
- Thousands separators ('60.000') are a known trap; wrong totals there are real findings.
- Single run, one model, small sample: treat as indicative, not as a benchmark.
