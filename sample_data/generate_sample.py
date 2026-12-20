"""Generates a synthetic 3-month UPI/bank statement with realistic, messy bank text (no real data).
Run from the repo root:  python sample_data/generate_sample.py
Writes sample_data/transactions.csv (messy, the default demo) - the AI has to make sense of it."""
import csv, random
from datetime import date, timedelta

random.seed(7)
OPENING = 140000.0            # savings-account balance on 1 Sep (enough for a 3-month safety fund + idle cash)
rows, bal = [], OPENING
d, end = date(2026, 9, 1), date(2026, 11, 30)
MON = {9: "SEP", 10: "OCT", 11: "NOV"}


def ref():
    return str(random.randint(430000000000, 439999999999))


def add(day, desc, amt):
    global bal
    bal += amt
    rows.append([day.isoformat(), desc, round(amt, 2), round(bal, 2)])


GROCERY = ["UPI/{r}/BIGBASKET/okaxis", "UPI/{r}/DMART READY/okicici", "UPI/{r}/SHARMA KIRANA STORE/ybl",
           "POS 4829XXXX1123 RELIANCE FRESH"]
FOOD = ["UPI/{r}/SWIGGY/okicici", "UPI/{r}/ZOMATO ONLINE ORDER/ybl", "UPI/{r}/SWIGGY INSTAMART/okaxis"]
TRANSPORT = ["UPI/{r}/UBER INDIA SYSTEMS/okhdfcbank", "POS IOCL PETROL PUMP 40021", "UPI/{r}/OLA CABS/ybl"]
FRIEND = ["IMPS/P2A/{r}/RAHUL SHARMA", "UPI/{r}/AMIT KUMAR/ybl", "UPI/{r}/PRIYA S/okaxis"]
SHOP = ["UPI/{r}/AMAZON PAY INDIA/apl", "UPI/{r}/FLIPKART INTERNET/ybl", "UPI/{r}/MYNTRA DESIGNS/okaxis"]

while d <= end:
    m = MON[d.month]
    if d.day == 1:  add(d, f"NEFT-ACMETECH PVT LTD-SAL {m}26-{ref()[:6]}", 75000)
    if d.day == 3:  add(d, random.choice([f"UPI/{ref()}/RAMESH K/RENT {m}/ybl", f"UPI/{ref()}/मकान किराया {m}/okicici"]), -20000)
    if d.day == 5:  add(d, f"ACH D- HDFC LTD-HOME LOAN-{random.randint(1000,9999)}", -7000)
    if d.day == 8:  add(d, f"UPI/{ref()}/JIO PREPAID RECHARGE/okhdfcbank", -599)
    if d.day == 10: add(d, f"UPI/{ref()}/ACT FIBERNET/ybl", -799)
    if d.day == 12: add(d, f"BBPS/BESCOM ELECTRICITY BILL {m}", -round(random.uniform(1500, 2300), 0))
    if d.weekday() in (0, 3) or random.random() < 0.1:
        add(d, random.choice(GROCERY).format(r=ref()), -round(random.uniform(500, 1100), 0))
    if random.random() < 0.28: add(d, random.choice(FOOD).format(r=ref()), -round(random.uniform(250, 550), 0))
    if d.weekday() == 5:       add(d, random.choice(TRANSPORT).format(r=ref()), -round(random.uniform(600, 1100), 0))
    if random.random() < 0.09: add(d, random.choice(FRIEND).format(r=ref()), -round(random.uniform(500, 1800), 0))
    if random.random() < 0.05: add(d, random.choice(SHOP).format(r=ref()), -round(random.uniform(1200, 3200), 0))
    d += timedelta(days=1)

# A synthetic maturity credit for the FD-maturity trigger.
add(date(2026, 11, 28), "NEFT-FD MATURITY CREDIT-REF123456", 100000)

with open("sample_data/transactions.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["date", "description", "amount", "balance"]); w.writerows(rows)
print(len(rows), "rows; final balance", rows[-1][3])
