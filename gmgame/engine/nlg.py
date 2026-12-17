"""Writing engine: a small grammar (banks + templates + slots) with persona styles and de-duplication, so feeds rarely repeat a sentence.
Only public facts (box scores, standings, events) are ever passed in — never hidden ratings.
Template syntax: {slot}  <bank>  {a|b|c} (inline choice)."""
import random, re, collections

BANKS = {
 'win_verb': ['beat', 'topped', 'handled', 'outlasted', 'got past', 'took down', 'edged', 'rolled past', 'knocked off', 'dispatched'],
 'blowout_verb': ['routed', 'demolished', 'steamrolled', 'dismantled', 'blew out', 'ran away from', 'cruised past', 'embarrassed'],
 'close_verb': ['survived', 'held off', 'edged', 'squeaked past', 'got by', 'withstood a late push from'],
 'adj_big': ['huge', 'monster', 'dominant', 'massive', 'commanding', 'absurd', 'all-world', 'special'],
 'adj_good': ['strong', 'solid', 'efficient', 'steady', 'sharp', 'impressive', 'confident', 'polished'],
 'adj_bad': ['ugly', 'sloppy', 'flat', 'lifeless', 'rough', 'disjointed', 'brutal', 'painful'],
 'night': ['night', 'performance', 'showing', 'outing', 'game', 'effort'],
 'scored': ['scored', 'poured in', 'dropped', 'put up', 'finished with', 'racked up', 'erupted for', 'went for', 'tallied'],
 'carried': ['carried', 'led', 'powered', 'lifted', 'dragged', 'pushed'],
 'pulled_away': ['pulled away', 'took control', 'broke it open', 'seized control', 'put it away', 'took over'],
 'late_run': ['a late run', 'a fourth-quarter surge', 'a closing 12-2 burst', 'a huge stretch in the fourth', 'a 10-0 spurt late', 'a clutch finish'],
 'crowd': ['The building was rocking.', 'The crowd was on its feet.', 'The place erupted.', 'It got loud in there.', 'You could feel the building shake.'],
 'laugh': ['😭', '💀', '🤣', '😂', '🫠'], 'fire': ['🔥', '🚨', '⚡', '🏀', '👀'], 'sad': ['😬', '😔', '🥲', '😤', '💔'],
 'wow': ['Wow.', 'Unreal.', 'Nuts.', 'Come on.', 'Absolutely wild.', 'Stop it.', 'No way.', 'Are you kidding me?', 'What a game.'],
 'ok_defense_note': ['The defense is driving it.', 'The offense is carrying them.', 'Both ends are trending up.', 'Shot quality has been the story.'],
 'ok_defense': ['defense', 'perimeter defense', 'rim protection', 'switching', 'point-of-attack defense', 'rebounding', 'transition defense'],
 'trend_good': ['rolling', 'locked in', 'humming', 'surging', 'rolling along', 'on a heater'],
 'trend_bad': ['slumping', 'sinking', 'spinning their wheels', 'stuck in the mud', 'falling apart', 'in free fall'],
 'inj_verb': ['is out with', 'will miss time with', 'was ruled out with', 'is dealing with', 'left the game with', 'was sidelined by'],
 'concern': ['Not ideal.', 'Big blow.', 'That hurts.', 'Tough timing.', 'Everyone is watching this one.', 'Depth gets tested now.'],
 'eras': ['in a long time', 'all season', 'in years', 'since the opener', 'this month'],
}

# --- event templates ---------------------------------------------------------------------------------------------------------------------
T = {
 'final_bot': ['FINAL: {w} {ws}, {l} {ls}. {star} led the way with {line}.', 'FINAL | {w} {ws}, {l} {ls} — {star}: {line}.', '{w} {ws}, {l} {ls} (F). Top performer: {star} ({line}).', 'Final: {w} <win_verb> {l}, {ws}-{ls}. {star} had {line}.'],
 'final_bot_ot': ['FINAL/{ot}: {w} {ws}, {l} {ls}. {star}: {line}.', '{w} <win_verb> {l} {ws}-{ls} in {ot}. {star} finished with {line}.'],
 'beat_recap': ['The {w} <win_verb> the {l} {ws}-{ls}. {star} <scored> {pts} on {fg} shooting{extra}.', '{w} {ws}, {l} {ls}: {star} was the difference with {line}.', '{star} <scored> {pts} as the {w} got a {ws}-{ls} win over the {l}.', 'A <adj_good> <night> from {star} ({line}) helped the {w} get past the {l}, {ws}-{ls}.'],
 'beat_recap_easy': ['The {w} <blowout_verb> the {l} {ws}-{ls}. {star} <scored> {pts} on {fg} shooting{extra}.', '{star} <scored> {pts} and the {w} were never really threatened in a {ws}-{ls} win over the {l}.', '{w} {ws}, {l} {ls}. {star} ({line}) and company made it comfortable.'],
 'beat_close': ['The {w} <close_verb> the {l}, {ws}-{ls}. {star} <scored> {pts} on {fg} shooting{extra}.', 'It took everything, but the {w} held on, {ws}-{ls}. {star} finished with {line}.'],
 'beat_loss': ['The {l} fell to the {w}, {ws}-{ls}. {star} <scored> {pts} for the {w}. {coach_line}', 'A <adj_bad> <night> for the {l}, who dropped one to the {w} {ws}-{ls}. {star} had {line} against them.', '{l} {ls}, {w} {ws}. The {l} had no answer for {star} ({line}).'],
 'milestone_pts': ['{p} <scored> {pts} on {fg} shooting. That is {pts_ct} games of 30+ this season.', '{pts}. {p} was <adj_big> tonight ({line}).', '{p}: {pts} points, {reb} boards, {ast} assists. {when_note}', '<fire> {p} just <scored> {pts} against the {opp}.'],
 'milestone_50': ['{p} <scored> {pts}. FIFTY. That is the highest-scoring game in the league this season.', '<wow> {p} dropped {pts} on the {opp}. {fg} from the field.', '{pts} points for {p}. Nobody has a bigger game this year.'],
 'milestone_td': ['Triple-double for {p}: {line}.', '{p} has a triple-double ({line}) — {td_ct} of them this season.', '<fire> {p} filled the stat sheet: {line}.', '{p} with {pts}/{reb}/{ast}. Triple-double number {td_ct}.'],
 'milestone_threes': ['{p} hit {tpm} threes tonight ({tpm}-of-{tpa}). {when_note}', '<fire> {tpm} triples for {p} against the {opp}.', '{p} could not miss from deep: {tpm}-for-{tpa}.'],
 'game_winner': ['<wow> {p} hits the game-winner with {secs} seconds left. {w} {ws}, {l} {ls}.', '{p}. GAME-WINNER. {w} <win_verb> {l} {ws}-{ls}. <crowd>', 'The {w} win it on a {p} {shot} with {secs} left. {ws}-{ls}.', '<fire><fire> {p} wins it for the {w}! {ws}-{ls} over {l}.'],
 'buzzer': ['BUZZER-BEATER. {p} wins it for the {w}, {ws}-{ls}. <wow>', '{p} at the horn!!! {w} {ws}, {l} {ls}. <fire>', 'Are you kidding me? {p} buries it as time expires. {w} win {ws}-{ls}.'],
 'comeback': ['The {w} trailed by {deficit} and still won, {ws}-{ls}. <wow>', '{deficit}-point comeback for the {w}! {star} led the charge with {line}.', 'Down {deficit}, the {w} stormed back to <win_verb> the {l} {ws}-{ls}.'],
 'blowout': ['The {w} <blowout_verb> the {l}, {ws}-{ls}. It was over by halftime.', '{w} {ws}, {l} {ls}. That one got ugly early.', '{margin}-point win for the {w}. The {l} never had a chance.'],
 'upset': ['UPSET: the {w} (<rec_w>) <win_verb> the {l} (<rec_l>), {ws}-{ls}.', 'Nobody saw that coming. {w} {ws}, {l} {ls}.', 'The {w} just <win_verb> a team that has won {l_streak} straight? Respect.'],
 'streak_w': ['The {team} have won {n} straight. <trend_good_t>', '{n} in a row for the {team}. <fire>', '{team} win No. {n} in a row, <win_verb> the {opp} {ws}-{ls}.'],
 'streak_l': ['The {team} have lost {n} straight. <trend_bad_t>', '{n} straight losses for the {team}. Something has to change.', 'Another loss. The {team} are now {n} games under water in a row.'],
 'injury_beat': ['{p} <inj_verb> {kind}. Expected return: {est}. <concern>', '{team} injury update: {p} ({kind}), {est}.', 'Bad news for the {team}: {p} <inj_verb> {kind} and could be out {est}.'],
 'injury_insider': ['{team} {tag} {p} <inj_verb> {kind}; the timeline is {est}.', "Injury news: the {team}: {p} ({kind}) is expected to be out {est}.", '{p} of the {team} <inj_verb> {kind}. The expectation is {est}.', 'The {team} are bracing for {p} to miss {est} ({kind}).'],
 'injury_fan': ['no no no not {p} {sad}', 'if {p} is out {est} we are cooked', 'praying for {p}. {kind}. {sad}', '{p} getting hurt is the worst news of the week.', '{est}?? {p} is the whole offense...'],
 'series_clinch': ['The {w} are heading to the {nxt}! They <win_verb> the {l} {sw}-{sl}.', '{w} eliminate {l}, {sw}-{sl}. {star} led all scorers in the clincher.', 'It is over. {w} advance, {sw}-{sl}.'],
 'series_lead': ['{leader} lead the series {a}-{b} after {ws}-{ls} in Game {g}.', 'Game {g}: {w} {ws}, {l} {ls}. {leader} up {a}-{b}.'],
 'champion': ['THE {w} ARE NBA CHAMPIONS! 🏆', 'Champions. The {w} <win_verb> the {l} to win the title, {sw}-{sl}.', '🏆 {w}. World champions. {star} is Finals MVP.'],
 'buzzer_neg': ['{p} at the buzzer. Are you serious. {w} {ws}, {l} {ls}.', 'no way. {p} just ended us. {ws}-{ls}.', 'that was a good defensive possession and he hit it anyway. {p}. brutal.'],
 'game_winner_neg': ['{p} hits the winner and we lose {ws}-{ls}. I am going for a walk.', 'we had them. {p} had other plans.', 'another loss on a last-second shot. {p}. {sad}'],
 'cup_final': ['The {w} win the NBA Cup, <win_verb> the {l} {ws}-{ls}. {star}: {line}.', '🏆 NBA Cup champions: {w}.'],
 'take_pos': ['{team} look like a real contender. <ok_defense> is the reason.', 'I keep saying it: the {team} are better than their record. {when_note}', 'The {team} are <trend_good> and nobody wants to talk about it.', '{p} is playing at an MVP level right now. {when_note}'],
 'take_neg': ['The {team} are not a serious team. {when_note}', 'I am worried about {team}. The <ok_defense> is falling apart.', 'Fire everyone in the {team} front office. I am serious.', '{p} cannot keep carrying this team alone.'],
 'take_nerd': ['{team} are {team_net} points per game better than their opponents over the last {k}. <ok_defense_note>', '{p} is averaging {ppg} points on {ts}% true shooting. That is real efficiency.', '{team} have a {team_net} margin over their last {k} games; the record undersells them.', '{p}: {ppg} ppg on {ts}% true shooting. Keep an eye on that.'],
 'take_nerd_neg': ['The {team} have been outscored by {team_net_abs} points a game over their last {k}. That is a trend, not noise.', '{p} is at {ts}% true shooting this season. The volume costs the {team} more than it gives them.'],
 'fan_win': ['LET\'S GOOO {team}!!! {star} was unreal tonight {fire}', 'what a win. {star} MVP. i said it.', '{team} fans are eating tonight', 'just beat the {opp}, {star} for president', 'That is how you play. {team} all day {fire}'],
 'fan_loss': ['lost to the {opp}. i do not want to talk about it {sad}', '{team} lose again. fire the coach.', 'my heart cannot take this team', 'unwatchable. {coach_line_fan}', '{opp} dunked on us and we deserved it {laugh}'],
 'shootaround': ['<wow> {team} <pulled_away> after {pull}.', 'Hot take: {team} are for real. {when_note}', 'Cold take: {p} is the best player in the league right now. Argue with me.', 'Watch {p}. Every night he does {line_short}.'],
 'power_blurb': ['{team} ({rec}) — {trend} <trend_good> after {win_ct} wins in their last ten.', '{team} ({rec}): {star} keeps carrying the load.', '{team} ({rec}) slide after dropping {loss_ct} of ten. <concern>'],
 'ladder_blurb': ['{p} ({team}) — {line_short}; the {team} are {rec}.', '{p}: {pts} ppg on {ts} true shooting for a {rec} team.'],
}

PERSONAS = {
 'bot_league': dict(open=[''], close=[''], emoji=0.0, case='normal'),
 'bot_stats': dict(open=['📊 '], close=[''], emoji=0.0, case='normal'),
 'bot_pulse': dict(open=['🔔 ', '⚡ ', ''], close=[''], emoji=0.0, case='normal'),
 'beat': dict(open=[''], close=[''], emoji=0.02, case='normal'),
 'nerd': dict(open=['📈 ', '', 'Numbers check: '], close=[''], emoji=0.0, case='normal'),
 'hot': dict(open=['', 'LISTEN. ', 'Say it with me: '], close=[' Not debatable.', ' Write it down.', '!!', ''], emoji=0.2, case='emph'),
 'old': dict(open=['', 'Fundamentals. '], close=[' That is how the game is played.', ' Old school.', ''], emoji=0.0, case='normal'),
 'narr': dict(open=['', 'Story of the night: '], close=[' This is why we watch.', ' Remember this one.', ''], emoji=0.05, case='normal'),
 'contra': dict(open=['', 'Unpopular opinion: '], close=[' Fight me.', ' Nobody is saying it.', ''], emoji=0.05, case='normal'),
 'homer': dict(open=['', 'My team: '], close=[' Best fans in basketball.', ' We are so back.', ''], emoji=0.3, case='emph'),
 'insider': dict(open=['Sources: ', 'League sources tell me: ', ''], close=[''], emoji=0.0, case='normal'),
 'fan_homer': dict(open=[''], close=[''], emoji=0.5, case='lower'),
 'fan_doomer': dict(open=[''], close=[''], emoji=0.3, case='lower'),
 'fan_meme': dict(open=[''], close=[' bro', ' fr', ' lmao', ''], emoji=0.6, case='lower'),
 'fan_stats': dict(open=[''], close=[''], emoji=0.05, case='normal'),
}

class Writer:
    def __init__(self, seed=0, memory=800):
        self.rng = random.Random(seed); self.recent = collections.deque(maxlen=memory); self.recent_set = collections.Counter(); self.count = 0; self.dupes_avoided = 0
    def _bank(self, name): return self.rng.choice(BANKS[name])
    def expand(self, tpl, ctx, depth=0):
        if depth > 6: return tpl
        def inline(m): return self.rng.choice(m.group(1).split('|'))
        tpl = re.sub(r'\{([^{}|]*\|[^{}]*)\}', inline, tpl)
        def bank(m):
            k = m.group(1)
            if k in BANKS: return self._bank(k)
            if k.endswith('_t') and k[:-2] in BANKS: return self._bank(k[:-2])
            return ctx.get(k, '')
        tpl = re.sub(r'<([a-z_]+)>', bank, tpl)
        def slot(m): return str(ctx.get(m.group(1), ''))
        out = re.sub(r'\{([a-zA-Z_0-9]+)\}', slot, tpl)
        if re.search(r'<[a-z_]+>|\{[a-z_]+\}', out) and depth < 4: return self.expand(out, ctx, depth + 1)
        return out
    @staticmethod
    def _grammar(text):
        text = re.sub(r'\b([Aa]) (?=[aeiouAEIOU])(?!(?:one|uni|use|eu|ubi))', lambda m: ('An ' if m.group(1) == 'A' else 'an '), text)
        text = re.sub(r'\b([Aa]) (?=(8|11|18|80|81|82|83|84|85|86|87|88|89)\b)', lambda m: ('An ' if m.group(1) == 'A' else 'an '), text)
        return text
    def _style(self, text, persona, mood='neu', deco=True):
        st = PERSONAS.get(persona, PERSONAS['beat']); r = self.rng
        text = (r.choice(st['open']) if (deco or persona.startswith('bot') or persona == 'insider') and not (text and ord(text[0]) > 0x2000) else '') + text + (r.choice(st['close']) if deco else '')
        if st['case'] == 'lower': text = text.lower().replace('{', '')
        elif st['case'] == 'emph' and r.random() < 0.6:
            words = text.split(); i = r.randrange(len(words)); words[i] = words[i].upper(); text = ' '.join(words)
        if r.random() < st['emoji'] and not any(ord(ch) > 0x2000 for ch in text): text += ' ' + r.choice({'pos': BANKS['fire'], 'neg': BANKS['sad'], 'neu': BANKS['fire'] + BANKS['laugh']}.get(mood, BANKS['fire']))
        return self._grammar(re.sub(r'\s+', ' ', text).strip())
    def say(self, key, ctx, persona='beat', mood='neu'):
        deco = key.startswith(('take', 'shootaround', 'game_winner', 'buzzer'))
        opts = T[key]; best = None
        for attempt in range(14):
            raw = self.expand(self.rng.choice(opts), ctx); txt = self._style(raw, persona, mood, deco); best = txt
            if self.recent_set[txt] == 0: break
            self.dupes_avoided += 1
        if len(self.recent) == self.recent.maxlen: self.recent_set[self.recent[0]] -= 1
        self.recent.append(best); self.recent_set[best] += 1; self.count += 1
        return best
