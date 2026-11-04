from __future__ import annotations

BAN_PATTERNS = [('\\bonly\\s*fans?\\b|\\bof\\s+page\\b|\\bo\\W?f\\W?m?\\b(?=.*(link|bio|page|sub))', 'names OnlyFans / OF'), ('\\bfanvue\\b', 'names Fanvue (the paid page) in public copy'), ('link\\s+in\\s+(my\\s+)?bio\\s+for', "direct 'link in bio for …' CTA"), ('\\b(sub(scribe)?|join)\\b.{0,24}\\b(page|content|site)\\b.{0,24}\\b(hot|spicy|exclusive|adult|nsfw|18)', 'direct subscribe-for-adult CTA'), ('\\bnsfw\\b|\\bxxx\\b|\\bp[o0]rn\\w*', 'explicit adult language'), ('\\bnude?s?\\b|\\bnaked\\b|\\btopless\\b', 'nudity language'), ('\\bsex\\s*(tape|cam|chat)\\b|\\bsext\\w*', 'explicit service language')]
SUPPRESS_PATTERNS = [('#\\w*(nsfw|onlyfans|fansly|fanvue|adult|xxx|porn|nude|lewd)\\w*', 'adult hashtag'), ('\\b(dm|message)\\s+me\\s+for\\b', "'DM me for …' solicitation"), ('\\bcheck\\s+(my|the)\\s+(bio|link)\\b', 'direct bio-link push (make it implicit instead)'), ('\\b(full|uncensored|unlocked)\\s+(video|version|content)\\b.{0,20}\\b(bio|link|page)\\b', 'explicit where-to-find pointer'), ('(?:\\bfree\\b.{0,12}){2,}', "spammy 'free free' phrasing"), ('\\$\\d+|\\bcash\\s*app\\b|\\bvenmo\\b|\\bpaypal\\b', 'payment language in public copy')]
IMPLICIT_CTAS = ['the uncut version is somewhere else…', 'VIPs know where the rest of this went', 'my exclusive content hits different', "you're only seeing 10% of this", 'the quiet ones always find the rest', "some things don't make it to the feed", 'if you know, you know 🤍', 'the good angles live elsewhere', 'this was the tame take', "posted the rest where the algorithm can't see"]

def lint_caption(text: str) -> dict:
    """Lint a public caption/hook/bio line for direct-CTA & adult-language violations.
    Returns {ok, violations:[{severity, match, why}], suggestions:[implicit CTA lines]}."""
    t = (text or '').lower()
    viol = []
    for pat, why in BAN_PATTERNS:
        m = re.search(pat, t, re.I)
        if m:
            viol.append({'severity': 'ban', 'match': m.group(0).strip(), 'why': why})
    for pat, why in SUPPRESS_PATTERNS:
        m = re.search(pat, t, re.I)
        if m:
            viol.append({'severity': 'suppress', 'match': m.group(0).strip(), 'why': why})
    return {'ok': not viol, 'violations': viol, 'suggestions': IMPLICIT_CTAS[:4] if viol else []}
