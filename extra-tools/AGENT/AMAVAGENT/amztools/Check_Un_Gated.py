import time
import re
import json
import requests
from collections import defaultdict
from time import sleep as wait
import os

# --- CONFIG ---
SERVER_URL = "http://localhost:51483"
WAIT_TIME = 2  # seconds between actions

resultData = defaultdict(list)
skippedProducts = defaultdict(list)


def _save_rows(data, worksheet_name):
    """Load the legacy Google Sheets dependency only in legacy batch mode."""
    if __package__:
        from .Sheet_Saver import Save
    else:
        from Sheet_Saver import Save
    Save(data, worksheet_name)

LWA_CLIENT_ID = "amzn1.application-oa2-client.5b8b71c8ff56492cbfe3e76508df84b9"
LWA_CLIENT_SECRET = (
    "amzn1.oa2-cs.v1.490ef4076b35d6f4568dab6be8a0b99b299cd4cb74fdf2029d8a1cec41833d1d"
)

LWA_REFRESH_TOKEN = "Atzr|IwEBIB8BOjVaAouBA6Nj_ZImCwWr9HdUDLKF2TONnTOaGS1VRvXwW1TjLHe5l3ZRub1gSjRDBg3fYSeqJAVENFF9Ehb7EY-t-mqblkmHX6DiUykKUOSFTdwghwgjMeuzRsaKjrrRSgjk2ucab5D1P2knb9vHnoUxyi_QJRnN7L1C9U0EZdkm7QLaVuWYSxfyt0dMuzYQBnbSuRfRR0ynUE1nHNpVcKG6c8TS78Acusqram9x7ZNtWvaAkuyl1rsePhiz7kLJAHGgMkvFVSt30gjkWu2m4xvuxAoMyNC7s3_KxqL0y8UHWMwg8jKivjQwE7ZHOqU"


class AmazonProductChecker:
    def __init__(self, client_id, client_secret, refresh_token, server_url, wait_time):
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.server_url = server_url
        self.wait_time = wait_time
        self.access_token = self.get_access_token()
        self.result_data = defaultdict(list)
        self.skipped_products = defaultdict(list)

    def get_access_token(self):
        url = "https://api.amazon.com/auth/o2/token"
        data = {
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }
        response = requests.post(url, data=data)
        print("Access token response:", response.text)
        response.raise_for_status()
        return response.json()["access_token"]

    def refresh_access_token(self):
        self.access_token = self.get_access_token()
        print("Access token refreshed.")

    def identifier_to_asin(
        self, identifier, identifier_type="UPC", marketplace_id="ATVPDKIKX0DER"
    ):
        url = (
            f"https://sellingpartnerapi-na.amazon.com/catalog/2022-04-01/items"
            f"?identifiers={requests.utils.quote(identifier)}&identifiersType={identifier_type}&marketplaceIds={marketplace_id}"
        )
        headers = {
            "accept": "application/json",
            "x-amz-access-token": self.access_token,
        }

        try:
            response = requests.get(url, headers=headers)
            data = response.json()

            if "items" in data and len(data["items"]) > 0:
                asin = data["items"][0].get("asin")
                return asin
            else:
                print(f"No ASIN found for identifier: {identifier}")
                return None
        except Exception as e:
            print(f"Error searching identifier '{identifier}': {e}")
            return None

    def title_to_asin(self, title, marketplace_id="ATVPDKIKX0DER"):
        url = (
            f"https://sellingpartnerapi-na.amazon.com/catalog/2022-04-01/items"
            f"?keywords={requests.utils.quote(title)}&marketplaceIds={marketplace_id}"
        )
        headers = {
            "accept": "application/json",
            "x-amz-access-token": self.access_token,
        }

        try:
            response = requests.get(url, headers=headers)
            data = response.json()

            if "items" in data and len(data["items"]) > 0:
                asin = data["items"][0].get("asin")
                return asin
            else:
                print(f"No ASIN found for title: {title}")
                return None
        except Exception as e:
            print(f"Error searching title '{title}': {e}")
            return None

    def search_key_to_asin(self, search_key, marketplace_id="ATVPDKIKX0DER"):
        key = str(search_key).strip()
        if not key:
            return None

        if re.fullmatch(r"[0-9]{8,14}", key):
            return self.identifier_to_asin(
                key, identifier_type="UPC", marketplace_id=marketplace_id
            )

        if re.fullmatch(r"[A-Z0-9]{10}", key, re.IGNORECASE):
            return key.upper()

        return self.title_to_asin(key, marketplace_id=marketplace_id)

    def check_restrictions(self, asin):
        url = f"https://sellingpartnerapi-na.amazon.com/listings/2021-08-01/restrictions?asin={asin}&conditionType=new_new&sellerId=A2TR1ONI5QOLW4&marketplaceIds=ATVPDKIKX0DER&reasonLocale=en_US"

        headers = {
            "accept": "application/json",
            "x-amz-access-token": self.access_token,
        }

        try:
            response = requests.get(url, headers=headers)
            data = response.json()
            print(f"Response for ASIN {asin}: {data}")
            if "errors" in data and data["errors"][0].get("code") == "Unauthorized":
                print("Access token expired, refreshing...")
                self.refresh_access_token()
                # Retry once
                response = requests.get(url, headers=headers)
                data = response.json()
            return data
        except Exception as e:
            print(f"Unexpected error checking ASIN {asin}: {e}")
            return {"errors": [{"message": str(e)}]}

    def fetch_search_keys_from_server(self):
        try:
            resp = requests.get(f"{self.server_url}/search-key")
            data = resp.json()
            print(data)
            if isinstance(data.get("data"), list):
                return [str(s).strip() for s in data["data"] if str(s).strip()]
            return []
        except Exception as e:
            print(f"Failed to fetch search key from server: {e}")
            return []

    def send_checked_data_to_server(self, results, skipped):
        with open("resultData.json", "r") as f:
            existing_data = json.load(f)
            payload = {"results": existing_data, "skipped": []}

        try:
            resp = requests.post(
                f"{self.server_url}/checkeddata",
                headers={"Content-Type": "application/json"},
                data=json.dumps(payload),
            )
            if resp.status_code == 200:
                print("✅ Checked data sent to server.")
            else:
                print(
                    f"⚠️ Server responded with status {resp.status_code}: {resp.text}"
                )
        except Exception as e:
            print(f"❌ Failed to send checked data to server: {e}")

    def process_titles(self, titles):
        self._process_titles(titles)

    def process_titles_and_save(self, titles, worksheet_name, batch_size=10):
        if (
            not isinstance(batch_size, int)
            or isinstance(batch_size, bool)
            or batch_size < 1
        ):
            raise ValueError("batch_size must be a positive integer")
        self._process_titles(titles, worksheet_name, batch_size)

    def _process_titles(self, titles, worksheet_name=None, batch_size=10):
        counter = 0
        batch_rows = []

        for title in titles:
            counter += 1
            if counter % 100 == 0:
                print("Refreshing access token...")
                self.refresh_access_token()
            asin = self.search_key_to_asin(title)
            if not asin:
                print(f"No ASIN found for title/UPC: {title}, skipping...")
                self.skipped_products["skipped"].append({"productUPC": title})
                row = [title, "", "ASIN not found"]
            else:
                wait(self.wait_time + 1)
                print(f"Checking: {title} - ASIN: {asin}")
                data = self.check_restrictions(asin)

                # Ensure asinsdata.json exists
                if not os.path.exists("asinsdata.json"):
                    with open("asinsdata.json", "w") as f:
                        json.dump({}, f)

                # Load old data
                try:
                    with open("asinsdata.json", "r") as f:
                        old_data = json.load(f)
                except (FileNotFoundError, json.JSONDecodeError):
                    old_data = {}

                # Merge
                old_data[title] = data
                with open("asinsdata.json", "w") as f:
                    json.dump(old_data, f, indent=4)

                if "errors" in data:
                    self.skipped_products["skipped"].append({"productUPC": title})
                    row = [title, asin, "Restriction check failed"]
                elif not data.get("restrictions"):
                    self.result_data[title].append(
                        {
                            "productASIN": asin,
                            "status": "✅ You can sell this item!",
                        }
                    )
                    row = [title, asin, self.result_data[title][-1]["status"]]
                else:
                    reason_info = data["restrictions"][0].get("reasons", [])[0]
                    reason_code = reason_info.get("reasonCode", "")
                    message = reason_info.get("message", "")

                    if reason_code == "NOT_ELIGIBLE":
                        status = (
                            f"❌ {message} You are not eligible to sell this product."
                        )
                    elif reason_code == "APPROVAL_REQUIRED":
                        status = (
                            "⚠️ Apply to sell. Approval is required. "
                            f"{message}"
                        )
                    else:
                        status = f"ℹ️ Status unknown. Reason: {message}"

                    self.result_data[title].append(
                        {"productASIN": asin, "status": status}
                    )
                    row = [title, asin, status]

            if worksheet_name is not None:
                batch_rows.append(row)
                if len(batch_rows) == batch_size:
                    self._save_result_data()
                    _save_rows(batch_rows, worksheet_name)
                    batch_rows = []

        if worksheet_name is not None and batch_rows:
            self._save_result_data()
            _save_rows(batch_rows, worksheet_name)

        self._save_result_data()

        # Optionally send to server
        # self.send_checked_data_to_server(dict(self.result_data), self.skipped_products["skippid"])

    def _save_result_data(self):
        # Save resultData.json
        with open("resultData.json", "w") as f:
            json.dump(dict(self.result_data), f, indent=4)


# --- CONFIG ---
# LWA_CLIENT_ID = "amzn1.application-oa2-client.5b8b71c8ff56492cbfe3e76508df84b9"
# LWA_CLIENT_SECRET = (
#     "amzn1.oa2-cs.v1.125f7e93012c23220035b57432b735034172c90f8adfa7e8d02c97404102dec6"
# )
# LWA_REFRESH_TOKEN = "Atzr|IwEBIIoBKW7BXRrH_RjDUHWYBtJKOwtqYxX9q5nmnuMa1xmvhkamOJGkVoDNrDoWVuHQ6ZFPGPeTJTCVigrQXOcoKniwmrkZyiFrg1chn0O0rfoi7_Rycfu6RwjgT73m-Tnf4lq60O8_gIhMrDjX-aCsKe7vI8MKMTyypijJTP6m19P5n0nzCP03RgTaRa-i_zztsWxy3cPPMLnbv0KiagmsuiXhvTv6Idp7OWkdMK6inBqTm3c6xdhRH5Qz6NvDcbiHPOJl68bvDdtDleZO9Xe_Ijw1Z29oOfRWyOqSEtNRc0nhmCXCDhwAy11gM067l_Wtfz2JwjxgthxW1oRgP29IvHig"
# SERVER_URL = "http://localhost:51483"
WAIT_TIME = 2  # seconds between actions

# Create resultData.json if not exists
if not os.path.exists("resultData.json"):
    with open("resultData.json", "w", encoding="utf-8") as f:
        json.dump({}, f, indent=4)


def Check_On_Amazon() -> str:
    """Legacy ADK compatibility tool backed by the current API endpoint.

    The current backend reads the user's stored /search-key values, uses that
    user's encrypted SP-API credentials, and persists the results. Keeping the
    network call here avoids duplicating credentials and restriction logic in
    the legacy agent package.
    """
    try:
        response = requests.post(f"{SERVER_URL}/check-products", json={}, timeout=3600)
        response.raise_for_status()
        payload = response.json()
        summary = payload.get("summary") or {}
        return json.dumps(
            {
                "status": payload.get("status", "success"),
                "message": "Amazon gated/ungated check completed.",
                "summary": summary,
            }
        )
    except Exception as exc:
        return json.dumps({"status": "error", "message": str(exc)})


def main():
    checker = AmazonProductChecker(
        client_id=LWA_CLIENT_ID,
        client_secret=LWA_CLIENT_SECRET,
        refresh_token=LWA_REFRESH_TOKEN,
        server_url=SERVER_URL,
        wait_time=WAIT_TIME,
    )
    brand_dict = {}
    category_dict = {
        "First_100": """B07SHPJF5C
B07RCK4TV5
B0CQRVLJGJ
B0CBRLJ5YR
B0CBRMGZZT
B0053Y61JW
B0F64Z9K3K
B0030FWBR2
B00BE27CYK
B09Q42NQ5D
B00BLKGJ2G
B00WYZYW12
B003BUDWOC
B0CZ9HGZZG
B0053GCO0A
B006O8AR9G
B01N918MKG
B0177IQHGI
B0C74G5JMS
B08VRG4K31
B0C69ZQKNZ
B00792C4ZG
B0CZ7DWLJD
B00UJGUUZU
B001RYLL0G
B008OFRQZU
B07VV58692
B07QSWWLG2
B0F8JH3LTT
B003E0RKGK
B0CQCXR5MF
B0GZ8HFN9R
B0CNW7PKCN
B09846PD5N
B0037LK0EU
B01D4M62XE
B003WA0BFO
B085F1YNM8
B000MV4C1U
B071J2ZMJ6
B092QW8RGM
B072LW6ZWK
B07H4YKBFK
B0CQDBFC29
B00FKYCS7Y
B0723BNH4K
B00FKYCS7Y
B001E17F5M
B01GHTMXUW
B004RUHWOG
B07YB3Q786
B014PCXKNW
B00B97OH3Y
B00I3R86MQ
B0CWF3GJ58
B00NPUQD9O
B09GH17PLH
B01EZA5EGU
B0B8JH529M
B0019ST4GS
B000C1VTIY
B0017JRE0W
B0BTJ11RN9
B00AHAJDQU
B0DCW4GY3X
B0DCW4GY3X
B0033VHDK8
B08K3QF1YN
B079Y882CJ
B0C8ZLXKNT
B000TAWBOY
B00DU5SMB6
B08DG2WSD6
B01L8K1V2G
B07HKP81ZY
B0F6Z1MYM7
B000NDS2CC
B07BK3ZCFW
B00125KZN4
B0030BQYM4
B0037P6GC6
B071WJNHTC
B00BN7ZZ8Q
B075JT6F3Q
B01BF6F20K
B006ZMNWYS
B07HDPVVSB
B0BW4PX1S1
B00G3IBGWO
B07Q2WHGWK
B0CRRVZWBJ
B0725XFZRL
B0725XG88G
B001FL1O1C
B004BDOPA8
B0080ZSQKS
B0037RKENQ
B0BRD81Z2F
B0B5FB9VGD
B0037S0XZE
B014UMKKYY""",
"Second_100": """B0042LCEZM
B013EYK6DY
B0CRL76CCK
B004JM68BU
B0728J73WY
B0002HYYHG
B08CJ6J3BP
B071W1671Z
B0037PT88K
B0DCGQ91JF
B071LNN3Z7
B09WVY7F42
B0152XTBX6
B003EMBY8I
B0F8JH3LTT
B06Y5SPJGM
B0BRQZ68WL
B0B1HXXLLL
B00E4KY6TI
B01LWIN3WN
B09CDJM6CG
B0CRL5ZVWB
B00OPX95TK
B0DSXYJP4S
B0B1HXYRVR
B09CD24CML
B00D3HXCXE
B01H3GUIXC
B0037PZA8C
B000ET7F8C
B09KH3NKMF
B00BSNL778
B0036V8EOO
B0CJRHQFSM
B01D643K9O
B0CJRLV7W8
B00M388AW2
B07G55713C
B00F4L843A
B00BSNL7A0
B00MVUQ4F2
B0CMPBBNRM
B07HQJSWQ4
B004IJ5AQ8
B07YY8JLBZ
B008CE8CA6
B003ZGENLS
B0082APV0O
B07BK56LJL
B005BD90G6
B0040DD8LG
B07B2VWJGH
B0H216VD2Z
B009KOBCAY
B07M9Y1D3V
B0CYM1GM1P
B004FW6VI4
B0F1G7QSYN
B0BD931HR6
B07BJZRBY2
B0B71BNF3C
B01EZA4E66
B07YK9JWH4
B0B21DW5DL
B083Y518Y5
B093HBBKQB
B006O89V9I
B0069S6ESY
B01N7DI81J
B0BS5VR7PH
B07N115LX1
B07JBK9PXN
B08C7X3Q37
B004FG852K
B0CHFSGMD9
B001E4EMM8
B0F13NNFV2
B0CMMP5PH2
B0GKV6JN1S
B004WJ7EMW
B002QIGO9U
B089WBX6FV
B09B3VS5T5
B0BGSVS43W
B019BYI2S2
B0024GD8J8
B0755HBS8Y
B000TASYUY
B0DPJ5SJ88
B0B29JDKLD
B0D6NNYW16
B0CWVLL9W2
B0CRL4YNYN
B0976WZKFT
B0DT4KC68Y
B0CWVNX52B
B002RDNJTC
B0CRL61ZMM
B01EZA6JGY
B0CRL5V7WX
B0B29H8P39""",
"Third_100": """B0CRL57LG4
B0BMW341NW
B01231Z15C
B084MYY4X7
B0BXFBRKYR
B004CWRHL2
B00BV4V55S
B016V0U390
B0716PVQVN
B084H8ZN4T
B06XSBNPMZ
B0853JJW5C
B07ST2WQ7M
B005NH6LSA
B09TSG3XC7
B073M6QCLB
B000TAY03O
B0CZ9J6SYS
B08P9QV18H
B007XEBFXW
B09343H1ZX
B0786F839M
B016V0U700
B005HJ20P2
B0CZ9JZMCS
B082FTR5G5
B08P9ZHXC7
B00THQQ1CO
B06WRP671T
B08KFG2JDY
B0CCJNGYTG
B01B4Y8HQ4
B085YCQD9J
B0CX772JX6
B07TLNGKNC
B003BQKUXW
B00CHKGP0U
B001DX8D2A
B004CWTRVA
B0DT9P3K72
B0CC5RNF58
B01EZA54CE
B01EZA5BW2
B000NCBSOM
B01CTFSQOK
B01LXZH65W
B0CRL6SZML
B00M0O660M
B07VS7HXRS
B001PM4K1M
B08R6BS4GC
B09TN89RBS
B003RHE5CC
B00GK0T3V6
B0752Y1VX5""",
"Fourth_100": """8700216739146
5056254538559
4770608257835
5056170361477
5000204407051
5019146017280
4005800230110
0716165177401
41689200657
4015400363002
5019146016924
5000186802585
5060556524530
8700216649155
5025730007308
4242005319848
5053249257679
5000204315592
5031468215823
5011632693268
5060470094799
5013919005382
5052197045390
8700216475105
5014749199296
5060475832884
5056272083444
5031468215830
08445291027435
4038033962091
0076344107392
5025364024832
10279906293
8006530103992
5013922080000
5060805531760
5000185118724
8700216003681
804548041521
0735029306702
5019146166940
5014749011031
4005800237522
5060194139837
5025135121500
5060060213937
8700216753548
08445291014893
5060033822685
5010287345409
4015400689331
5059512091469
5056383860187
5010789925130
5060471890116
3065890155169
5011792002726
5000204331752
8006530110532
5060139430913
5025971103388
5029053583679
5061094902590
5000166158893
8435495847663
5061048010395
5060470094577
08445291221703
5025135312571
4023103096707
5026445003791
5017915000525
8006530105668
8005852131140
5059001012500
05010065072466
5025155074589
8006530335867
5019146171050
6930265349559
8700216637671
5028181041907
8700216689403
8721201909115
5060470094157
5016519505764
5014107109448
5025971207239
8700216167314
5053249229744
5000325056893
5012144905290
5038581028859
5000204395648
5060033821640
5061094901067
5053249221625
5060151701114
5059001000989
5019146972022
6977728942438""",
"Fifth_100": """8006530124201
5413184913755
5011792002818
5000204256239
5060470090937
5060470090388
0847922082116
8700216776028
0847922037253
8006530214261
3057067309505
5029053569239
5065020495149
5024841001120
5012145000444
5900951299193
5000325055230
5011792002764
5035128700452
5000166160186
5060353220376
5014439217057
5060060213555
5023833005375
5000166159951
5013922036335
5061094900657
5038581168791
5011417550106
5050375047181
0195908302506
5029053573717
5025730012531
5060409360803
5022822201453
00071662170110
5013655218862
00071662127329
5060475831177
5060110223404
5056170359566
5023674203381
8006540806777
3362294070303
0042055213073
5053189099308
5034938500368
5018206593122
4084500838970
4015400675518
8700216633468
5060470095246
5060470090326
5060741617986
5000204484281
5011792008940
8006530314114
5060169998186
5061094901050
5998749144657
5038581170268
8001090672247
5011962530349
4015600414856
5031396646454
4015600789480
5015632105950
4015400850441
5055928632890
71662083786
4711377373982
8412765008504
05059001502919
5011417569658
0029695332098
5060333211028
5900951303159
5060357090128
5056008807757
7615400791170
5053249278322
5012144400108
0622356282239
4260325423717
5019145072624
3168437252908
5010287318007
5059001026972
5053249238913
5060359980328
5059001012142
5010394004718
0076344105343
5059001021694
8001090630636
8001841318103
5050895248105
5034938100131
8710505995634
5023861118269
5010287318014
07613034460462
8006540822647
815029006816
6975253983339
5023861120132
5050565531094
7290108137217
8411582875122
3574661728179
5038581149400
5025364007279
5025730012579
0018214803225
8721201909092
7638900461442
5053249253206
5029053580531
8435495849599
8700216782586
5019145115710
5061029211995
5000325049383
0793795535528
5060805531807
5060060210585
9300701100780
3574661727578
0628451909026
5028181041709
5060180032524
5053435127549
5050565852250
5019146171302
8006530342292
5038581087979
5060741617023
5050895248020
5026445002459
8006530191289
5060423981121
5060189110544
5053249276878
8700216297011
8006530191043
8006530153843
5029115828106
5010159030471
3086123770850
5029053585970
5060180810610
5027454403602
5019146538532
5038483189177
5060333210281
5053249271484
4897122204531
5050713533475
6295151501016
5025730012593
5060194133934
679602333160
5013922011042
5013919005344
8006530229616
8006530377324
5019146769455
3121040092118
5056008807733
5000101514784
8700216922692
0076344106012
3065890151567
0622356258395
0190228720931
0018214837053
5013919000776
5060189112500
8006530229333
5060060215511
5061015256931
5059001026644
8006540463284
5011417568859
5000101513039
5060569226636
5060556524547
8006530150361
5060741617993
0847922037307
5060180815011
5000325044586
5063435125248
8004260442169
8700216626682
5029053532592
5060184240208
9003579031452
8717399924689
8720181346668"""
            }
    if brand_dict:
    # Run The Check for each brand at the same time using asynchronous calls and save the results in different json files for each brand with name starting with the brand name and ending with _resultData.json
        for brand, search_keys_str in brand_dict.items():
            search_keys = [key.strip() for key in search_keys_str.splitlines() if key.strip()]
            print(f"Found {len(search_keys)} search keys to check on Amazon for brand {brand}.")
            checker.result_data.clear()
            checker.skipped_products.clear()
            checker.process_titles_and_save(search_keys, brand)
            # Save the resultData.json to a new file with the brand name
            with open(f"{brand}_resultData.json", "w", encoding="utf-8") as f:
                json.dump(dict(checker.result_data), f, indent=4)
    if category_dict:
        for category, search_keys_str in category_dict.items():
            search_keys = [key.strip() for key in search_keys_str.splitlines() if key.strip()]
            print(f"Found {len(search_keys)} search keys to check on Amazon for category {category}.")
            checker.result_data.clear()
            checker.skipped_products.clear()
            checker.process_titles_and_save(search_keys, category)
            # Save the resultData.json to a new file with the category name
            with open(f"{category}_resultData.json", "w", encoding="utf-8") as f:
                json.dump(dict(checker.result_data), f, indent=4)

    # search_keys = checker.fetch_search_keys_from_server()
#     search_keys_str = """asin list""
#     search_keys = [key.strip() for key in search_keys_str.splitlines() if key.strip()]

    # print(f"Found {len(search_keys)} search keys to check on Amazon.")
    # checker.process_titles(search_keys)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    if "--legacy-batch" in sys.argv:
        print("Checking un-gated products on Amazon in legacy batch mode...")
        main()
    else:
        repository_root = Path(__file__).resolve().parents[4]
        if str(repository_root) not in sys.path:
            sys.path.insert(0, str(repository_root))
        from amava_desktop.app import main as desktop_main

        raise SystemExit(desktop_main([sys.argv[0], "--checker"]))
