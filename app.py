from google.cloud import firestore
from flask import Flask, request, abort

from linebot.v3 import (
    WebhookHandler
)
from linebot.v3.exceptions import (
    InvalidSignatureError
)
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    ReplyMessageRequest,
    QuickReply,      #快速覆回覆要加入
    QuickReplyItem,  #快速覆回覆要加入
    MessageAction,   #快速覆回覆要加入
    TextMessage
)
from linebot.v3.webhooks import (
    MessageEvent,
    FollowEvent,
    UnfollowEvent,
    TextMessageContent
)


from stock import stockprice
from focus import checktime, replyitem
import time
import requests
import json
import os

'''
# 查詢股價進入點
def stockprice(stock_codes):
    codeno = f'tse_{stock_codes}.tw'
    timestamp = int(time.time() * 1000)
    api_url = f"https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={codeno}&_={timestamp}"
    rate = requests.get(api_url)
    req = rate.json()
    stock_data = req['msgArray']

    # --- 取值邏輯 ---
    code = stock_data[0].get('c')
    name = stock_data[0].get('n')
    price = stock_data[0].get('z', '-')
    bid_price = stock_data[0].get('b', '_').split('_')[0]
    yesterday_price = stock_data[0].get('y', '-')
    source = ""
    vol = stock_data[0].get('v', 'N/A')
    # --- 價格取值邏輯 ---
    if price == '-':
        if bid_price and bid_price != '-':
            price = bid_price
            source = "(委買)"
        elif yesterday_price and yesterday_price != '-':
            price = yesterday_price
            source = "(昨收)"
    price_int = price[0:-2]                 #prince值為字串，所以取到倒數兩位數
    # --- 漲跌計算邏輯 ---
    change = "N/A"
    percentage = "N/A"
    updown = "N/A"
    if yesterday_price != '-' and price != '-':
        change_val = float(price) - float(yesterday_price)
        if change_val > 0:
            updown = "▲"
        elif change_val < 0:
            updown = "▼"
        elif change_val == 0:
            updown = "--"

        percentage_val = (change_val / float(yesterday_price)) * 100
        change = f"{change_val:+.2f}"
        percentage = f"{percentage_val:+.2f}%"
    quotes = {}
    quotes = {
        '股票代碼': code,
        '公司簡稱': stock_data[0].get('n', 'N/A'),
        '成交價': price,
        '來源': source,
        '成交量': stock_data[0].get('v', 'N/A'),
            }
    text = f"{name}\n最新成交價:{price_int}{source}\n{updown}漲跌:{change}＊漲跌幅:{percentage}\n成交量:{vol}"
    return text
'''



with open('env.json', encoding='utf-8') as f: #把env檔讀進來
    env = json.load(f)


# 初始化 Firestore 資料庫客戶端
firestore_client = firestore.Client.from_service_account_json('stockapi.json')
# 指定 Firestore 中的 'stockDB' 集合 (Collection)
collection = firestore_client.collection('stockDB')




#LINEBOT SDK
app = Flask(__name__)


configuration = Configuration(access_token = env.get('ACCESS_TOKEN'))
handler = WebhookHandler(env.get('CHANNEL_SECRET'))


@app.route("/callback", methods=['POST'])
def callback():
    # get X-Line-Signature header value
    signature = request.headers['X-Line-Signature']

    # get request body as text
    body = request.get_data(as_text=True)
    app.logger.info("Request body: " + body)

    # handle webhook body
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        app.logger.info("Invalid signature. Please check your channel access token/channel secret.")
        abort(400)

    return 'OK'


@handler.add(MessageEvent, message=TextMessageContent)
def handle_message(event):
    print(event.message.text)
    print(event.source.user_id)
    messages = []

    # 提取 user_id
    user_id = event.source.user_id
    # 提取 text(使用者輸入的股票代號)
    stock_codes = event.message.text

    if stock_codes == 'q':
        text = '下面是你常查詢的四檔股票'
        reply = replyitem(user_id)
        items = []                        #創建一個空list

        for item in reply:
            item = QuickReplyItem(action=MessageAction(label = item,text = item))
            items.append(item)

        quick_reply = QuickReply(items=items)
        messages.append(TextMessage(text=text, quick_reply=quick_reply))

    # 執行查詢股價函式&紀錄查詢次數
    else:
        if len(stock_codes) == 4:
            checktime(stock_codes, user_id)  #紀錄股票查詢計次的函式
        retext = stockprice(stock_codes)
        messages.append(TextMessage(text=retext))

    with ApiClient(configuration) as api_client:
        line_bot_api = MessagingApi(api_client)
        profile = dict(line_bot_api.get_profile(event.source.user_id))
        display = profile.get('display_name') or 'NA'
        picture_url = profile.get('picture_url')
        # 將使用者資料更新，使用 merge=True 避免覆蓋現有資料
        collection.document(event.source.user_id).set({'display_name':display} | {'picture_url': picture_url}, merge=True) #
        #
        line_bot_api.reply_message_with_http_info(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                #messages=[TextMessage(text=retext)]
                messages=messages
            )
        )


#加入的紀錄程式
@handler.add(FollowEvent)
def handle_message(event):
    print(event.source.user_id)

    with ApiClient(configuration) as api_client:
        line_bot_api = MessagingApi(api_client)
        profile = dict(line_bot_api.get_profile(event.source.user_id))
        display = profile.get('display_name') or 'NA'
        welcome = f'Welcome {display}'

        collection.document(event.source.user_id).set(profile | {'follow': time.strftime('%Y/%m/%d-%H:%M:%S')}, merge=True)

        line_bot_api.reply_message_with_http_info(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=[TextMessage(text=welcome)]
            )
        )

#退出的紀錄程式
@handler.add(UnfollowEvent)
def handle_message(event):
    print(event.source.user_id)

    with ApiClient(configuration) as api_client:
        line_bot_api = MessagingApi(api_client)
        collection.document(event.source.user_id).update({'unfollow': time.strftime('%Y/%m/%d-%H:%M:%S')})


#首頁訊息，測試是否上線
@app.route("/")
def index():
    return "<h1>你看不見我</h1>"




if __name__ == "__main__":
    app.run(host="0.0.0.0",port=6880, debug=True)
