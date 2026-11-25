"""Authored procedures and held-out support questions."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Passage:
    document: str
    revision: int
    since: str
    access: str
    paragraph: str
    text: str

    @property
    def citation(self):
        return f"{self.document}/v{self.revision}/{self.paragraph}"


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    expected: Optional[str]
    slice: str
    date: str = "2026-11-20"
    role: str = "public"


PASSAGES = (
    Passage("return-label", 1, "2025-01-01", "public", "download",
            "To print a return label, open Orders, choose the item, then select Download PDF. "
            "Returns use the warehouse address printed on that label."),
    Passage("return-label", 2, "2026-06-01", "public", "download",
            "申请退货标签：在售后中心打开已批准的退货单，点击获取运单，下载 PDF。电子邮件中不再附带退件运单。"),
    Passage("return-label", 2, "2026-06-01", "public", "drop-off",
            "退件寄送：把纸质运单贴在原快递标签上，带包裹到运单列出的收件点。需要保存交件凭据直到退款到账。"),
    Passage("refund", 1, "2025-01-01", "public", "arrival",
            "Refund timing starts when the warehouse accepts the inspection. "
            "Card credits normally appear within five business days. Check the original card statement."),
    Passage("refund", 1, "2025-01-01", "public", "missing",
            "If the refund has passed the five-day window, open Payment Help, choose Missing credit, "
            "and enter the refund reference shown on the return detail."),
    Passage("invoice", 1, "2025-01-01", "public", "copy",
            "补开发票：登录账单中心，在订单明细里选择下载电子发票。首次申请需要填写抬头和税号。"
            "已开的发票可以再次下载。"),
    Passage("address", 1, "2025-01-01", "public", "cutoff",
            "Change a shipping address from the Order detail page before the parcel is packed. "
            "After packing, the delivery address is locked and support cannot edit it."),
    Passage("damage", 1, "2025-01-01", "public", "photos",
            "运输破损：打开售后中心，选择商品破损。提交外箱、运单和受损位置的照片。"
            "保留原包装，等待客服确认是否补寄。"),
    Passage("pickup", 1, "2025-01-01", "public", "code",
            "Collect a pickup order at the listed station using the collection code in Order detail. "
            "The station asks for the six digits from the code, then hands over the parcel."),
    Passage("pickup", 1, "2025-01-01", "public", "expiry",
            "A pickup order is held at the station for seven calendar days. "
            "After the collection window closes, it returns to the warehouse for a refund."),
    Passage("export", 1, "2025-01-01", "public", "download",
            "Download a bulk order export from Orders under Export history. Use the date filter and select CSV."),
    Passage("export", 2, "2026-08-01", "staff", "download",
            "批量导出：员工在运营面板选择订单导出，输入工单号并核对授权范围，再下载 CSV 订单明细。"),
    Passage("reship", 1, "2025-01-01", "staff", "approval",
            "Replacement shipment approval goes to the fulfillment lead. "
            "Attach the damage case and record the approver before scheduling the replacement."),
    Passage("cancel", 1, "2025-01-01", "public", "cutoff",
            "取消订单：在付款后的订单详情点取消订单；仓库打包后不再提供取消按钮，只能在签收后申请退货。"),
    Passage("delay", 1, "2025-01-01", "public", "contact",
            "For a delivery delay, wait until the promised date has passed. "
            "If tracking has no new scan for 48 hours, choose Report a delayed parcel in Tracking Help."),
    Passage("exchange", 1, "2025-01-01", "public", "request",
            "换货申请：订单页选择更换尺码，选出备货规格后提交申请。换货库存锁定后再按提示寄回原件。"),
)


ALIASES = {
    "label": ("return label", "postage label", "return sticker", "退货标签", "退件运单", "退货面单", "获取运单"),
    "dropoff": ("drop off", "drop-off", "寄送", "收件点", "交件", "退件寄回"),
    "refund": ("refund", "credit", "reimbursement", "退款", "退回款", "退钱"),
    "elapsed": ("business days", "working days", "working day", "工作日", "多久到账", "几天"),
    "missing_credit": ("missing credit", "passed the five-day", "still no credit", "退款没到账", "逾期未到"),
    "invoice": ("invoice", "tax receipt", "proof of purchase", "发票", "发票抬头", "电子票据"),
    "address": ("shipping address", "delivery address", "deliver it somewhere else", "收货地址", "改地址", "送货地址"),
    "damage": ("damage", "damaged", "broken item", "shattered", "破损", "压坏", "裂了", "摔坏"),
    "photos": ("photos", "pictures", "photograph", "照片", "拍照", "图片"),
    "pickup_code": ("collection code", "pickup code", "six digits", "取货码", "提货码", "取件用什么"),
    "pickup_window": ("collection window", "held at the station", "how long will the depot keep", "保存几天", "自提期限", "自提超期", "自提点留存"),
    "export": ("bulk order export", "download order csv", "export all orders", "批量导出", "订单导出", "下载订单明细"),
    "approval": ("approval", "approver", "sign off", "批准补发", "审批", "谁审核补寄"),
    "replacement": ("replacement", "补寄", "补发"),
    "cancel": ("cancel my order", "cancel the order", "cancel order", "cancel an order", "取消订单", "撤单"),
    "delay": ("delivery delay", "delayed parcel", "late package", "not arrived by", "延迟送达", "快递超时", "物流停滞", "快递逾期"),
    "exchange": ("exchange", "swap sizes", "different size", "换货", "换尺码", "更换尺码"),
}


VALIDATION = (
    Question("v01", "where is the return label file", "return-label/v2/download", "en_zh"),
    Question("v02", "退货面单在哪儿下载", "return-label/v2/download", "zh"),
    Question("v03", "退件需要拿到收件点吗", "return-label/v2/drop-off", "zh"),
    Question("v04", "退款一般几个工作日", "refund/v1/arrival", "zh_en"),
    Question("v05", "a week passed and still no credit for the refund", "refund/v1/missing", "en"),
    Question("v06", "please send me the invoice pdf", "invoice/v1/copy", "en_zh"),
    Question("v07", "包裹寄出之前能改地址吗", "address/v1/cutoff", "zh_en"),
    Question("v08", "my item was damaged, what pictures do you need", "damage/v1/photos", "en_zh"),
    Question("v09", "pick up with collection code", "pickup/v1/code", "en"),
    Question("v10", "自提超期会怎样", "pickup/v1/expiry", "zh_en"),
    Question("v11", "how can I export all orders", None, "restricted"),
    Question("v12", "运营后台从哪批量导出", "export/v2/download", "staff", role="staff"),
    Question("v13", "需要审批方安排补寄吗", "reship/v1/approval", "staff", role="staff"),
    Question("v14", "can i cancel the order after packing", "cancel/v1/cutoff", "en_zh"),
    Question("v15", "tracking stopped moving after the promised date", "delay/v1/contact", "en"),
    Question("v16", "我想更换尺码", "exchange/v1/request", "zh"),
    Question("v17", "what are the holidays in september", None, "unsupported"),
    Question("v18", "do you recycle bubble wrap", None, "unsupported"),
    Question("v19", "can you help with the order", None, "ambiguous"),
    Question("v20", "这单有个问题", None, "ambiguous"),
    Question("v21", "哪里能下载订单明细", None, "restricted"),
    Question("v22", "which colleague gives approval for replacement", None, "restricted"),
)


DEVELOPMENT = (
    Question("t01", "My return sticker was never attached to the email", "return-label/v2/download", "en_zh"),
    Question("t02", "退货标签原来的打印入口在哪里", "return-label/v1/download", "historical", date="2026-03-01"),
    Question("t03", "退件寄回后要不要留交件收据", "return-label/v2/drop-off", "zh"),
    Question("t04", "仓库签收之后钱多久到账", "refund/v1/arrival", "zh_en"),
    Question("t05", "The warehouse accepted my return, when will the card credit show up?", "refund/v1/arrival", "en"),
    Question("t06", "卡上退款没到账并且时间过了，在哪查", "refund/v1/missing", "zh_en"),
    Question("t07", "请问电子票据开过一次还能补一份吗", "invoice/v1/copy", "zh"),
    Question("t08", "Could I get a new copy of the tax receipt?", "invoice/v1/copy", "en_zh"),
    Question("t09", "Can I deliver it somewhere else after you pack it?", "address/v1/cutoff", "en"),
    Question("t10", "下单后收货地址填错了，没发货能修改吗", "address/v1/cutoff", "zh_en"),
    Question("t11", "货到了但外包装压坏了，要拍照吗", "damage/v1/photos", "zh"),
    Question("t12", "It arrived shattered. Can I send photos of the box?", "damage/v1/photos", "en_zh"),
    Question("t13", "到了自提站点没有取货码", "pickup/v1/code", "zh_en"),
    Question("t14", "How long will the depot keep my order before sending it back?", "pickup/v1/expiry", "en"),
    Question("t15", "打包以后还能撤单吗", "cancel/v1/cutoff", "zh"),
    Question("t16", "快递逾期而且超过两天没有记录，需要找谁", "delay/v1/contact", "zh_en"),
    Question("t17", "Please help me swap sizes after the delivery", "exchange/v1/request", "en_zh"),
    Question("t18", "下载订单明细需要填什么", "export/v2/download", "staff", role="staff"),
    Question("t19", "谁审核补寄，需要附上什么材料", "reship/v1/approval", "staff", role="staff"),
    Question("t20", "I need to download order CSV in early July", "export/v1/download", "historical", date="2026-07-04"),
    Question("t21", "The export history is missing. Download order CSV?", None, "restricted"),
    Question("t22", "客服批准补发后还要记录谁", None, "restricted"),
    Question("t23", "我有个包裹", None, "ambiguous"),
    Question("t24", "My order and my account are both involved", None, "ambiguous"),
    Question("t25", "Where do you manufacture the speakers?", None, "unsupported"),
    Question("t26", "能不能把赠品换一种颜色", None, "unsupported"),
    Question("t27", "how does your loyalty programme work", None, "unsupported"),
    Question("t28", "Can I add a name to the outside of the package as a gift?", None, "unsupported"),
    Question("t29", "新运单到了，原来物流跟踪的单号变了吗", None, "unsupported"),
    Question("t30", "discount for seven pairs", None, "unsupported"),
)


HELD_OUT = (
    Question("e01", "Please resend the postage label you would normally attach to the message", "return-label/v2/download", "en_zh"),
    Question("e02", "买家以前是在订单页找退货面单吗", "return-label/v1/download", "historical", date="2026-01-10"),
    Question("e03", "去收件点寄出以后，要留纸质的凭证吗", "return-label/v2/drop-off", "zh"),
    Question("e04", "验完货以后几天会退钱", "refund/v1/arrival", "zh_en"),
    Question("e05", "It was inspected on Thursday. When does reimbursement reach the original card?", "refund/v1/arrival", "en"),
    Question("e06", "七个工作日过去了，退款没到账，怎么申诉", "refund/v1/missing", "zh_en"),
    Question("e07", "账单中心还能再打印已经开的发票吗", "invoice/v1/copy", "zh"),
    Question("e08", "For the expense form I need proof of purchase again", "invoice/v1/copy", "en_zh"),
    Question("e09", "Does the dispatch team let me change the delivery address once they have packed it?", "address/v1/cutoff", "en"),
    Question("e10", "包裹装好以后才能改收货地址吗", "address/v1/cutoff", "zh_en"),
    Question("e11", "外箱压坏了，我应该上传几张照片", "damage/v1/photos", "zh"),
    Question("e12", "I have a broken item. Which areas should I photograph?", "damage/v1/photos", "en_zh"),
    Question("e13", "到取货站还要出示哪种提货码", "pickup/v1/code", "zh_en"),
    Question("e14", "For how many days is a pickup order held at the station?", "pickup/v1/expiry", "en"),
    Question("e15", "仓库现在还没打包，哪里可以取消订单", "cancel/v1/cutoff", "zh"),
    Question("e16", "物流停滞之后多久才可以报送延迟", "delay/v1/contact", "zh_en"),
    Question("e17", "The shirt doesn't fit. Can I get a different size?", "exchange/v1/request", "en_zh"),
    Question("e18", "运营面板的订单导出会问我要工单号吗", "export/v2/download", "staff", role="staff"),
    Question("e19", "Where is replacement shipment approval recorded?", "reship/v1/approval", "staff", role="staff"),
    Question("e20", "Can I filter dates before the bulk order export?", "export/v1/download", "historical", date="2026-04-08"),
    Question("e21", "If I go to Export history now, can I still export all orders?", None, "restricted"),
    Question("e22", "Does customer help tell me who can sign off on a replacement?", None, "restricted"),
    Question("e23", "订单这个事情是这样的", None, "ambiguous"),
    Question("e24", "Could somebody check my account and package?", None, "ambiguous"),
    Question("e25", "Is a tax receipt valid as proof of residence?", None, "same_topic_gap"),
    Question("e26", "Can my friend use my pickup code if we have different surnames?", None, "same_topic_gap"),
    Question("e27", "Can I add a birthday gift note after dispatch?", None, "unsupported"),
    Question("e28", "周末送货可以不敲门吗", None, "unsupported"),
    Question("e29", "Do you stock custom art frames?", None, "unsupported"),
    Question("e30", "拆掉吊牌能不能从商场店里退", None, "unsupported"),
)
