'use strict';

// Made by `uv run python -m scripts.extension_addresses` from the lists of the two cards. Never edit it by hand.
const ADDRESSES = {
  "eclass": [
    "/api/v1/users/self/profile",
    "/api/v1/courses\\?enrollment_state=active&include\\[\\]=term&per_page=100&page=[\\w.~%-]+",
    "/api/v1/courses\\?enrollment_state=active&include\\[\\]=syllabus_body&include\\[\\]=total_scores&include\\[\\]=teachers&per_page=100&page=[\\w.~%-]+",
    "/api/v1/courses/\\d+/assignments\\?include\\[\\]=submission&per_page=100&page=[\\w.~%-]+",
    "/api/v1/courses/\\d+/discussion_topics\\?only_announcements=true&per_page=100&page=[\\w.~%-]+",
    "/learningx/api/v1/courses/\\d+/modules\\?include_detail=true",
    "/learningx/api/v1/courses/\\d+/lessons/attendances",
    "/learningx/api/v1/courses/\\d+/lessons",
    "/api/v1/courses/\\d+/tabs",
    "/learningx/api/v1/courses/\\d+/resources_db",
    "/api/v1/courses/\\d+/files\\?per_page=100&page=[\\w.~%-]+",
    "/learningx/api/v1/learningx_board/courses/\\d+/boards",
    "/learningx/api/v1/learningx_board/courses/\\d+/boards/\\d+/posts\\?page=[\\w.~%-]+",
    "/api/v1/courses/\\d+/discussion_topics\\?per_page=100&page=[\\w.~%-]+",
    "/api/v1/courses/\\d+/discussion_topics/\\d+/view",
    "/api/v1/courses/\\d+/pages\\?per_page=100&page=[\\w.~%-]+",
    "/api/v1/courses/\\d+/pages/[\\w.~%-]+/revisions/latest",
    "/api/v1/courses/\\d+/modules/\\d+/items/\\d+\\?include\\[\\]=content_details",
    "/api/v1/calendar_events\\?type=event&all_events=true&context_codes\\[\\]=course_\\d+&per_page=100&page=[\\w.~%-]+",
    "/api/v1/courses/\\d+/groups\\?only_own_groups=true&include\\[\\]=users&per_page=100&page=[\\w.~%-]+",
    "/api/v1/courses/\\d+/assignment_groups\\?include\\[\\]=assignments&include\\[\\]=submission&include\\[\\]=score_statistics&per_page=100&page=[\\w.~%-]+",
    "/api/v1/courses/\\d+/students/submissions\\?include\\[\\]=submission_comments&include\\[\\]=rubric_assessment&include\\[\\]=assignment&per_page=100&page=[\\w.~%-]+",
    "/api/v1/courses/\\d+/quizzes\\?per_page=100&page=[\\w.~%-]+",
    "/api/v1/conversations\\?scope=inbox&per_page=100&page=[\\w.~%-]+",
    "/api/v1/conversations/\\d+\\?auto_mark_as_read=false",
    "/api/v1/files/\\d+(?:[?&]verifier=[\\w-]+)?",
    "/files/\\d+/download\\?download_frd=1&preview=1(?:[?&]verifier=[\\w-]+)?"
  ],
  "library": [
    "/pyxis-api/1/api/charges\\?offset=0&max=100",
    "/pyxis-api/1/api/holds\\?offset=0&max=100&isExpired=false",
    "/pyxis-api/1/api/blocks\\?offset=0&max=1000",
    "/pyxis-api/1/api/my-activity-count\\?activity=charge,hold,overdued",
    "/pyxis-api/1/api/room-floors-and-chargeable-dates\\?roomTypeId=1",
    "/pyxis-api/1/api/rooms\\?roomTypeId=1&smufMethodCode=PC&hopeDate=\\d{4}-\\d\\d-\\d\\d",
    "/pyxis-api/1/api/room-charges",
    "/pyxis-api/api/room-no-show-count"
  ]
};
