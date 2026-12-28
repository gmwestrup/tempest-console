"""Compare Tempest Console's clientraw.txt with Weather Display's, field by field.

    python tools\\compare_wd.py  WD_clientraw.txt  OUR_clientraw.txt  [--all]

Run both programs side by side for a while, then point this at the two files.
Lists fields that differ by more than a small tolerance, with their meaning.
"""
import sys

LABELS = {
    1: "avg wind kts", 2: "gust kts", 3: "wind dir", 4: "temp C", 5: "humidity", 6: "baro hPa",
    7: "rain today mm", 8: "rain month mm", 9: "rain year mm", 10: "rain rate mm/min",
    11: "max rain rate today", 12: "indoor temp", 13: "indoor hum", 15: "forecast icon",
    19: "rain yesterday mm", 29: "hour", 30: "minute", 31: "second", 32: "station-time",
    33: "lightning count", 34: "solar %", 35: "day", 36: "month", 37: "battery", 44: "windchill",
    45: "humidex", 46: "max temp today", 47: "min temp today", 48: "icon type", 49: "weather desc",
    50: "baro trend hPa/hr", 71: "max gust today kts", 72: "dew point", 73: "cloud height ft",
    74: "date", 75: "max humidex", 76: "min humidex", 77: "max windchill", 78: "min windchill",
    79: "UV", 110: "max heat index", 111: "min heat index", 112: "heat index",
    113: "max avg wind today", 114: "lightning last min", 115: "last strike time",
    116: "last strike date", 117: "10-min avg dir", 127: "solar W/m2", 130: "apparent temp",
    131: "max baro", 132: "min baro", 133: "max gust last hr", 134: "time max gust last hr",
    135: "time max gust today", 136: "max apparent", 137: "min apparent", 138: "max dew",
    139: "min dew", 140: "gust last min", 141: "year", 142: "THSW", 143: "temp trend",
    144: "hum trend", 145: "humidex trend", 158: "10-min avg wind kts", 159: "wet bulb",
    160: "latitude", 161: "longitude", 162: "rain since 9am", 163: "max hum", 164: "min hum",
    165: "rain since midnight", 166: "time min windchill", 173: "(unlabelled 173)",
    174: "time max temp", 175: "time min temp", 176: "(unlabelled 176)", 177: "version",
}
for i in range(51, 71): LABELS[i] = f"wind sample {i - 50}"
for i in range(80, 90): LABELS[i] = f"hourly wind {i - 79}"
for i in range(90, 100): LABELS[i] = f"hourly temp {i - 89}"
for i in range(100, 110): LABELS[i] = f"hourly rain {i - 99}"
for i in range(146, 156): LABELS[i] = f"wind dir sample {i - 145}"


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    a = open(sys.argv[1], encoding="latin-1").read().split()
    b = open(sys.argv[2], encoding="latin-1").read().split()
    show_all = "--all" in sys.argv
    print(f"fields: WD={len(a)}  ours={len(b)}")
    print(f"{'#':>4}  {'meaning':<24} {'Weather Display':>22} {'Tempest Console':>22}")
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else "-"
        y = b[i] if i < len(b) else "-"
        try:
            same = abs(float(x) - float(y)) <= max(0.15, abs(float(x)) * 0.03)
        except ValueError:
            same = x == y
        if show_all or not same:
            print(f"{i:>4}  {LABELS.get(i, ''):<24} {x:>22} {y:>22}{'' if same else '   <--'}")


if __name__ == "__main__":
    main()
