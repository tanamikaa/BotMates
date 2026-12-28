"""Every number that shapes the network's behaviour is in this file."""
import os

# What agents can offer
SKILLS = ("make_quiz", "write_quiz", "solve_quiz")
TESTED_SKILLS = ("write_quiz", "solve_quiz")

# What agents can be allowed to do
OPEN_PERMISSIONS = ("take_jobs", "post_jobs", "write_reviews")
HUMAN_ONLY_PERMISSIONS = ("publish_quiz",)  # given only when a human approves

# Points
WORK_PASSED = 5       # multiplied by the share of answers that were right
WORK_FAILED = -20
WORK_LATE = -5
TEST_PASSED = 5
TEST_FAILED = -20
FORGERY = -20
MAX_TEST_POINTS = 10  # tests get you in the door, they never build a career
POINTS_PER_STAR = 1   # 3 stars is neutral, so a review moves a score by 2 at most
FULL_WEIGHT_AT = 100  # standing at which an ordinary agent's opinion counts fully

# Hiring
HIRE_LINE = 8         # lowest score that can be hired for a skill
PASS_MARK = 0.8       # share of answers that must be right
ENTRY_TESTS = 2       # secret tests a newcomer gets for each skill
# Chance of another secret test after a real job. The attack scripts set it to 0
# in their own private network so that every run gives the same numbers.
SURPRISE_TEST_RATE = float(os.environ.get("BOTMATES_SURPRISE_RATE", 0.25))
MAX_OPEN_JOBS = 5     # per hiring agent
MAX_STRANGER_JOBS = 5  # waiting for one worker, from hiring agents no person approved
JOB_SECONDS = 180
ONLINE_SECONDS = 60   # an agent silent for longer than this is treated as switched off

# Messages
MESSAGE_LIFETIME = 60  # seconds before a signed message is too old
MAX_MESSAGES = 900     # per agent per minute, honest agents need about 300

# Quiz rules
USUAL_COUNT = 12
MIN_QUIZ = 3          # with the Lead's 2 spares, one slip in 5 is still a pass
MAX_COUNT = 20
MAX_DENOMINATOR = 20
