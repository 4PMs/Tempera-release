export type IndustryKey = "commerce" | "finance" | "manufacturing" | "health" | "public" | "education" | "travel" | "logistics" | "game" | "telecom" | "energy" | "other";

/** The industries a RoE is usually written for, with the words that name each, in Korean and English. Order matters: the first that matches wins. */
const WORDS: [IndustryKey, RegExp][] = [
  ["finance", /금융|은행|보험|증권|카드|핀테크|뱅킹|bank|financ|insur|fintech/i],
  ["commerce", /커머스|쇼핑|유통|리테일|마켓|commerce|retail|shop|market/i],
  ["manufacturing", /제조|공장|산업|설비|\bOT\b|\bICS\b|스마트팩토리|manufactur|factory|industrial/i],
  ["health", /의료|병원|헬스|바이오|제약|health|medical|hospital|pharma|bio/i],
  ["public", /공공|정부|행정|지자체|기관|군|국방|gov|public|agency|defen[cs]e/i],
  ["education", /교육|학교|대학|에듀|edu|school|universit/i],
  ["travel", /항공|여행|숙박|호텔|관광|travel|airline|hotel|tour/i],
  ["logistics", /물류|운송|배송|택배|항만|logistic|shipping|transport|delivery/i],
  ["game", /게임|엔터|미디어|콘텐츠|game|media|entertain/i],
  ["telecom", /통신|텔레콤|네트워크 사업|telecom|carrier|isp/i],
  ["energy", /에너지|전력|발전|가스|석유|energy|power|utility|oil/i],
];

/** Which industry a free-text name is, or `other`: names are whatever a person typed, so a name that is not recognised still gets an icon. */
export function industryKey(name: string | undefined | null): IndustryKey {
  const text = (name ?? "").trim();
  if (!text) return "other";
  return WORDS.find(([, pattern]) => pattern.test(text))?.[0] ?? "other";
}

/** The industries offered as a quick pick when naming a template. */
export const COMMON_INDUSTRIES: { key: IndustryKey; name: string }[] = [
  { key: "commerce", name: "이커머스" }, { key: "finance", name: "금융" }, { key: "manufacturing", name: "제조·OT" }, { key: "health", name: "의료" },
  { key: "public", name: "공공" }, { key: "education", name: "교육" }, { key: "travel", name: "여행" }, { key: "logistics", name: "물류" },
  { key: "game", name: "게임·미디어" }, { key: "telecom", name: "통신" }, { key: "energy", name: "에너지" },
];
