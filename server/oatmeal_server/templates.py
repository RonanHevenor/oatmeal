"""Note templates: built-ins plus the person's own (<home>/templates.json).

A template is a list of sections; the writer uses each heading as a "### " heading, in order, and leaves out
sections the meeting gave nothing for. "### Next steps" is not a section: it always comes from the verified
commitments, as without a template."""

from __future__ import annotations

AUTO = "auto"
FALLBACK = "general"


def _t(tid: str, name: str, *sections: tuple[str, str]) -> dict:
    return {"id": tid, "name": name, "builtin": True,
            "sections": [{"heading": h, "guidance": g} for h, g in sections]}


BUILTINS: list[dict] = [
    _t("general", "General",
       ("Topics", "One section per theme discussed, each under its own specific heading (e.g. \"Pricing: Annual "
                  "vs Monthly\") in place of this one; main points with sub-bullets for figures, names, examples "
                  "and reasons."),
       ("Decisions", "Only what was explicitly agreed or settled, and why."),
       ("Open questions", "Unresolved issues, disagreements and things someone still has to find out.")),
    _t("one_on_one", "1:1",
       ("Updates", "What they have been working on since last time: progress, wins, shipped work."),
       ("Challenges", "Blockers, frustrations, workload and concerns, and how they are feeling about them."),
       ("Feedback", "Feedback given in either direction, with the specific example behind it."),
       ("Growth", "Career goals, skills to build, opportunities and support discussed."),
       ("Agreements", "Priorities, changes or help that was agreed.")),
    _t("standup", "Stand-up",
       ("Done", "What each person finished since the last stand-up, by name."),
       ("Today", "What each person is working on next, by name."),
       ("Blockers", "Anything in someone's way, who raised it and who can unblock it."),
       ("Parked", "Topics taken offline after the stand-up, and who is involved.")),
    _t("sales", "Sales call",
       ("Prospect", "Company, the people on the call and their roles, what they use today."),
       ("Needs and pain points", "Problems they described, their impact and urgency; their own words where it "
                                 "matters."),
       ("Budget and timeline", "Budget, pricing discussed, decision timeline, buying process and who signs off."),
       ("Objections", "Concerns and pushback, and how each was answered."),
       ("Competition", "Alternatives they use or are evaluating, and how we compare in their eyes.")),
    _t("customer_discovery", "Customer discovery",
       ("Background", "Who they are: role, company, team and the context around the problem."),
       ("Current workflow", "How they deal with the problem today: tools, workarounds, time and money spent."),
       ("Pain points", "Frustrations and unmet needs, how often they hit and how much they hurt; telling quotes."),
       ("Reactions", "Responses to ideas, demos or pricing shown: enthusiasm, doubts, what they would pay."),
       ("Insights", "Surprises, patterns and assumptions confirmed or broken; what to test next.")),
    _t("user_interview", "User interview",
       ("Participant", "Who they are and the experience relevant to the product."),
       ("Goals", "What they are trying to get done and why it matters to them."),
       ("Experience", "Tasks they tried or described: what worked, where they got stuck or confused."),
       ("Feedback", "Likes, dislikes and requests; quotes where the exact words matter."),
       ("Takeaways", "Usability problems and opportunities, most important first.")),
    _t("hiring_interview", "Hiring interview",
       ("Candidate", "Current role, background and experience relevant to the job."),
       ("Strengths", "Evidence of the skills and qualities the role needs, with the examples they gave."),
       ("Concerns", "Gaps, weak answers or red flags, with the evidence for each."),
       ("Their questions", "What the candidate asked and what that says they care about."),
       ("Logistics", "Availability, notice period, compensation expectations and other processes.")),
    _t("team_meeting", "Team meeting",
       ("Updates", "Progress and news, by project or by person."),
       ("Discussion", "Topics debated: options considered and the arguments for and against."),
       ("Decisions", "What was decided, by whom, and why."),
       ("Risks and blockers", "Risks, dependencies and blockers raised, and who is on them."),
       ("Open questions", "What is still unresolved and needs an answer.")),
    _t("lecture", "Lecture",
       ("Main argument", "The topic, the speaker and the central thesis in a few bullets."),
       ("Key concepts", "Definitions, ideas and frameworks, each explained briefly with its example."),
       ("Details", "Formulas, dates, figures, steps and evidence worth remembering."),
       ("Questions", "Questions asked and the answers given; points left unclear."),
       ("To review", "Readings, assignments, deadlines and topics flagged for later.")),
    _t("brainstorm", "Brainstorm",
       ("Goal", "The problem or question being brainstormed, and any constraints."),
       ("Ideas", "Every idea raised, grouped by theme, with who suggested it and a one-line description."),
       ("Favourites", "Ideas that got the most support, and why."),
       ("Concerns", "Objections, risks and trade-offs raised against ideas."),
       ("Open questions", "What needs research or a decision before going further.")),
]

BUILTIN_IDS = {t["id"] for t in BUILTINS}


def find(templates: list[dict], tid: str | None) -> dict | None:
    return next((t for t in templates if t["id"] == tid), None)
