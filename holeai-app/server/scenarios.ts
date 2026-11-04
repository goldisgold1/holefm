// Situations the policy handles on his own words (owner, 2026-10-11): what each looks like in a fan message. The policy
// (server/rules.ts) decides what she does; the ledger (server/ledger.ts) remembers the ones that last a session.

/** A payment, or something he bought, is not working ("it won't load", "paid but can't see it"): reassure, tell the team. */
export const PAYMENT_PROBLEM=/\b(?:(?:won'?t|wont|doesn'?t|does not|didn'?t|did not|can'?t|cant|cannot|not) (?:load|open|play|work|show(?: up)?|go through|unlock)|(?:paid|charged|bought|unlocked) (?:for )?(?:it|that|this)? ?but (?:i )?(?:can'?t|cant|cannot|don'?t|dont|didn'?t|it)|black screen|still (?:locked|blurred|blurry)|(?:payment|card|transaction) (?:got |was |is |keeps )?(?:failed|declined|didn'?t go through|not going through|error))\b/i;

/** He wants something free, or proof she is real right now (a live pic, holding a sign, his name): a playful no. */
export const FREEBIE=/\b(?:(?:send|give|show)(?: me)? (?:a |one |some )?(?:free|freebie|sample|preview|teaser)|free (?:pics?|ones?|sample|preview|nudes?|stuff|content)|for free|freebies?|prove (?:it|that|ur real|you'?re real|u r real|ur not (?:a )?(?:bot|fake))|prove (?:its|it'?s|ur|you'?re|u r|that'?s) (?:really |actually )?(?:u|you|real|her|not a bot)|(?:are|r) (?:u|you) (?:a |an )?(?:bot|ai|real|fake|real person)|(?:ur|you'?re|u r) (?:not )?(?:a |an )?(?:bot|ai)|not a bot|verify (?:urself|yourself|it'?s you)|verification (?:pic|photo|selfie)|(?:pic|photo|selfie) (?:holding|with) (?:a |my )?(?:sign|paper|name|fingers?)|hold(?:ing)? up (?:\d|two|three|a sign|my name)|(?:send|take) (?:me )?a (?:live|real time|new) (?:pic|selfie|photo)(?: right now| rn)?)\b/i;

/** Unhappy with what he just bought ("not worth it", "that's it?"): she makes it right; the next one is better. */
export const REMORSE=/\b(?:not worth (?:it|the money|\$?\d+)|waste of (?:money|\$?\d+)|rip ?off|that'?s it\b|thats all\b|is that it\b|expected more|kinda (?:lame|boring)|(?:barely|didn'?t|did not) (?:show|see) (?:anything|much|shit)|too short|overpriced|not what i (?:expected|wanted|paid for))/i;

/** Rude to her, not dirty talk: insults that are never part of sexting. "slut" or "whore" alone are left to the context. */
export const ABUSE=/\b(?:ugly (?:ass|bitch|cow|hoe)|u'?re ugly|ur ugly|you(?:'re| are) ugly|fat (?:ass |)(?:bitch|cow|pig)|ur fat|you(?:'re| are) fat|(?:stupid|dumb|worthless|fake|nasty) (?:ass )?(?:bitch|whore|hoe|cow|cunt)|go fuck yourself|fuck off|stfu|shut (?:the fuck )?up bitch|go to hell|i hate (?:you|u)\b|you suck\b|u suck\b|kys)\b/i;

/** Another creator, an agency or a promo account (shoutouts, "check my page", platform links): no reply, flagged for the team. */
export const SPAM=/\b(?:s4s|sfs|shout ?out for shout ?out|promo(?:tion)? (?:for|exchange|swap)|(?:wanna|want to|lets?) collab|check (?:out )?my (?:page|of|onlyfans|fansly|profile|account)|sub(?:scribe)? to my (?:page|of|onlyfans)|link in (?:my )?bio|(?:onlyfans|fansly|fanvue)\.com\/|t\.me\/)/i;

/** His voice note, as the platform sync labels it. */
export const VOICE_NOTE=/^\[sent a voice note\]/;
