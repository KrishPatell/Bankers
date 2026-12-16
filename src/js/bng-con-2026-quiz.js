(function () {
  "use strict";

  function initQuiz() {
    var app = document.querySelector("[data-bng-quiz]");
    if (!app) return;

    var configUrl = app.getAttribute("data-config-url");
    var statusPanel = app.querySelector("[data-quiz-status]");
    var statusDate = app.querySelector("[data-quiz-event-date]");
    var playPanel = app.querySelector("[data-quiz-play]");
    var resultPanel = app.querySelector("[data-quiz-result]");
    var questionWrap = app.querySelector("[data-quiz-question-wrap]");
    var questionNumber = app.querySelector("[data-quiz-question-number]");
    var questionText = app.querySelector("[data-quiz-question]");
    var options = app.querySelector("[data-quiz-options]");
    var progress = app.querySelector("[data-quiz-progress]");
    var progressCategory = app.querySelector("[data-quiz-category]");
    var progressBar = app.querySelector("[data-quiz-progress-bar]");
    var previousButton = app.querySelector("[data-quiz-previous]");
    var nextButton = app.querySelector("[data-quiz-next]");
    var submitButton = app.querySelector("[data-quiz-submit]");
    var participantName = app.querySelector("[data-quiz-participant-name]");
    var registrationId = app.querySelector("[data-quiz-registration-id]");
    var participantStatus = app.querySelector("[data-quiz-participant-status]");
    var submitStatus = app.querySelector("[data-quiz-submit-status]");
    var scoreText = app.querySelector("[data-quiz-score]");
    var summary = app.querySelector("[data-quiz-summary]");
    var review = app.querySelector("[data-quiz-review]");
    var retakeButton = app.querySelector("[data-quiz-retake]");
    var config = null;
    var state = {
      currentIndex: 0,
      answers: [],
      submitted: false,
      submitting: false,
      participantName: "",
      registrationId: "",
      startedAt: 0,
      submissionId: "",
    };
    var quizIsActive = false;
    var eventsBound = false;

    function setPanel(panel, visible) {
      if (panel) panel.hidden = !visible;
    }

    function createElement(tag, className, text) {
      var element = document.createElement(tag);
      if (className) element.className = className;
      if (text !== undefined) element.textContent = text;
      return element;
    }

    function getSelectedAnswer() {
      return state.answers[state.currentIndex];
    }

    function animateQuestion(render) {
      questionWrap.classList.add("is-changing");
      window.setTimeout(function () {
        render();
        window.requestAnimationFrame(function () {
          questionWrap.classList.remove("is-changing");
        });
      }, 120);
    }

    function renderQuestion() {
      var question = config.questions[state.currentIndex];
      var total = config.questions.length;
      var selected = getSelectedAnswer();
      var lastQuestion = state.currentIndex === total - 1;

      progress.textContent = "Question " + (state.currentIndex + 1) + " of " + total;
      progressCategory.textContent = config.category;
      progressBar.style.width = (((state.currentIndex + 1) / total) * 100) + "%";
      progressBar.setAttribute("aria-valuenow", String(state.currentIndex + 1));
      questionNumber.textContent = "Question " + (state.currentIndex + 1);
      questionText.textContent = question.question;
      options.textContent = "";
      options.setAttribute("aria-label", question.question);

      question.options.forEach(function (option) {
        var button = createElement("button", "conference-quiz-option");
        var label = createElement("span", "conference-quiz-option-label", option.id);
        var copy = createElement("span", "conference-quiz-option-copy", option.text);
        button.type = "button";
        button.setAttribute("role", "radio");
        button.setAttribute("aria-checked", selected === option.id ? "true" : "false");
        button.setAttribute("data-option-id", option.id);
        button.appendChild(label);
        button.appendChild(copy);
        if (selected === option.id) button.classList.add("is-selected");
        options.appendChild(button);
      });

      previousButton.disabled = state.currentIndex === 0;
      nextButton.hidden = lastQuestion;
      submitButton.hidden = !lastQuestion;
    }

    function showQuestion() {
      animateQuestion(renderQuestion);
    }

    function showStart() {
      quizIsActive = true;
      setPanel(statusPanel, false);
      setPanel(playPanel, true);
      setPanel(resultPanel, false);
      renderQuestion();
    }

    function showComingSoon() {
      quizIsActive = false;
      setPanel(statusPanel, true);
      setPanel(playPanel, false);
      setPanel(resultPanel, false);
    }

    function showPlay() {
      quizIsActive = true;
      setPanel(statusPanel, false);
      setPanel(playPanel, true);
      setPanel(resultPanel, false);
      renderQuestion();
    }

    function newSubmissionId() {
      if (window.crypto && typeof window.crypto.randomUUID === "function") return window.crypto.randomUUID();
      return String(Date.now()) + "-" + Math.random().toString(36).slice(2, 14);
    }

    function renderReview(resultData) {
      var total = config.questions.length;
      review.textContent = "";

      resultData.review.forEach(function (reviewItem, index) {
        var question = config.questions[index];
        var answer = reviewItem.selectedOption;
        var correct = reviewItem.correct === true;

        var item = createElement("article", "conference-quiz-review-item " + (correct ? "is-correct" : "is-incorrect"));
        var heading = createElement("h4", "conference-quiz-review-question", "Question " + (index + 1) + ": " + question.question);
        var result = createElement("p", "conference-quiz-review-result", correct ? "Correct" : "Incorrect");
        var answerText = question.options.find(function (option) { return option.id === answer; });
        var correctText = question.options.find(function (option) { return option.id === reviewItem.correctOption; });
        var details = createElement("p", "conference-quiz-review-details");
        details.appendChild(document.createTextNode("Your answer: " + (answerText ? answerText.id + ". " + answerText.text : "Not answered") + " · Correct answer: " + correctText.id + ". " + correctText.text));
        var explanation = createElement("p", "conference-quiz-review-explanation", reviewItem.explanation);
        item.appendChild(heading);
        item.appendChild(result);
        item.appendChild(details);
        item.appendChild(explanation);
        review.appendChild(item);
      });

      scoreText.textContent = "Provisional Score: " + resultData.totalScore + "/" + total;
      summary.textContent = "Correct: " + resultData.correctAnswers + " · Incorrect: " + resultData.incorrectAnswers + " · Provisional Percentage: " + resultData.percentage + "%";
    }

    function readParticipantDetails() {
      var name = participantName ? String(participantName.value || "").trim() : String(state.participantName || "").trim();
      var identifier = registrationId ? String(registrationId.value || "").trim() : String(state.registrationId || "").trim();
      return { name: name, registrationId: identifier };
    }

    function validParticipantName(name) {
      return name.length >= 2 && name.length <= 120;
    }

    function validMobileNumber(identifier) {
      var digits = identifier.replace(/\D/g, "");
      return /^[+()\-\s\d]{7,20}$/.test(identifier) && digits.length >= 7 && digits.length <= 15;
    }

    function syncParticipantDetails(clearErrors) {
      var details = readParticipantDetails();
      state.participantName = details.name;
      state.registrationId = details.registrationId;
      if (clearErrors && participantStatus) participantStatus.textContent = "";
      return details;
    }

    function bindParticipantField(field) {
      if (!field) return;
      ["input", "change", "blur", "animationstart"].forEach(function (eventName) {
        field.addEventListener(eventName, function () {
          syncParticipantDetails(true);
        });
      });
    }

    function submittedAtIst() {
      return new Intl.DateTimeFormat("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: true,
      }).format(new Date()) + " IST";
    }

    function localQuizResult() {
      var reviewData = config.questions.map(function (question, index) {
        var selectedOption = state.answers[index];
        var correctOption = question.correctOption;
        return {
          questionNumber: index + 1,
          selectedOption: selectedOption,
          correctOption: correctOption,
          correct: selectedOption === correctOption,
          explanation: question.explanation || "",
        };
      });
      var correctAnswers = reviewData.filter(function (item) { return item.correct; }).length;
      return {
        correctAnswers: correctAnswers,
        incorrectAnswers: config.questions.length - correctAnswers,
        totalScore: correctAnswers,
        percentage: Math.round((correctAnswers / config.questions.length) * 100),
        review: reviewData,
      };
    }

    function answerCopy(index, answer) {
      var question = config.questions[index];
      var option = question.options.find(function (item) { return item.id === answer; });
      return option ? option.id + ". " + option.text : "Not answered";
    }

    function quizMessage(resultData, submittedAt, submissionId) {
      var lines = [
        "Source: BnG Con 2026 – Quiz Response",
        "Participant Name: " + state.participantName,
        "Mobile Number: " + state.registrationId,
        "Quiz Category: " + config.category,
        "",
      ];
      config.questions.forEach(function (_, index) {
        lines.push("Question " + (index + 1) + " Selected Answer: " + answerCopy(index, state.answers[index]));
      });
      lines.push(
        "",
        "Provisional Total Score: " + resultData.totalScore + "/" + config.questions.length,
        "Provisional Percentage: " + resultData.percentage + "%",
        "Submission Date and Time (IST): " + submittedAt,
        "Unique Submission ID: " + submissionId,
        "Scoring note: Score is calculated in the browser because the existing /api/contact endpoint does not perform quiz scoring. Verify winners separately.",
      );
      return lines.join("\n");
    }

    function submitQuiz() {
      if (state.submitting || !config) return;
      var details = syncParticipantDetails(false);
      if (!validParticipantName(details.name)) {
        if (participantStatus) participantStatus.textContent = "Please enter your name before submitting the quiz.";
        if (participantName) participantName.focus();
        return;
      }
      if (!validMobileNumber(details.registrationId)) {
        if (participantStatus) participantStatus.textContent = "Please enter a valid mobile number before submitting the quiz.";
        if (registrationId) registrationId.focus();
        return;
      }
      if (state.answers.some(function (answer) { return !answer; })) {
        if (participantStatus) participantStatus.textContent = "Please answer every quiz question before submitting the quiz.";
        return;
      }
      state.submitting = true;
      submitButton.disabled = true;
      if (submitStatus) submitStatus.textContent = "Saving your response…";
      var submissionId = state.submissionId || newSubmissionId();
      var resultData = localQuizResult();
      var submittedAt = submittedAtIst();
      var payload = {
        Name: state.participantName,
        "Phone-Number": state.registrationId,
        Message: quizMessage(resultData, submittedAt, submissionId),
        _form: "BnG Con 2026 – Quiz Response",
        _page: document.title || "BnG Conference 2026",
        _request_id: submissionId,
      };
      state.submissionId = submissionId;

      fetch("/api/contact", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": submissionId },
        body: JSON.stringify(payload),
      })
        .then(function (response) {
          return response.json().catch(function () { return {}; }).then(function (data) {
            if (!response.ok || !data.ok) throw new Error(data.error || "We could not save your quiz response.");
            return data;
          });
        })
        .then(function () {
          state.submitted = true;
          renderReview(resultData);
          setPanel(playPanel, false);
          setPanel(resultPanel, true);
        })
        .catch(function (error) {
          if (submitStatus) submitStatus.textContent = error.message;
        })
        .finally(function () {
          state.submitting = false;
          submitButton.disabled = false;
          if (submitStatus && state.submitted) submitStatus.textContent = "";
        });
    }

    function resetQuiz() {
      state.currentIndex = 0;
      state.answers = config.questions.map(function () { return null; });
      state.submitted = false;
      state.submitting = false;
      state.startedAt = Date.now();
      state.submissionId = newSubmissionId();
      if (participantStatus) participantStatus.textContent = "";
      if (submitStatus) submitStatus.textContent = "";
      showPlay();
    }

    function showError() {
      showComingSoon();
    }

    function bindEvents() {
      if (eventsBound) return;
      eventsBound = true;
      retakeButton.addEventListener("click", resetQuiz);
      bindParticipantField(participantName);
      bindParticipantField(registrationId);
      previousButton.addEventListener("click", function () {
        if (state.currentIndex > 0) {
          state.currentIndex -= 1;
          showQuestion();
        }
      });
      nextButton.addEventListener("click", function () {
        if (state.currentIndex < config.questions.length - 1) {
          state.currentIndex += 1;
          showQuestion();
        }
      });
      submitButton.addEventListener("click", submitQuiz);
      options.addEventListener("click", function (event) {
        var button = event.target.closest("[data-option-id]");
        if (!button) return;
        state.answers[state.currentIndex] = button.getAttribute("data-option-id");
        options.querySelectorAll("[data-option-id]").forEach(function (optionButton) {
          var isSelected = optionButton === button;
          optionButton.classList.toggle("is-selected", isSelected);
          optionButton.setAttribute("aria-checked", isSelected ? "true" : "false");
        });
      });
    }

    function loadConfig() {
      var separator = configUrl.indexOf("?") === -1 ? "?" : "&";
      var requestUrl = configUrl + separator + "v=" + Date.now();
      return fetch(requestUrl, { credentials: "same-origin", cache: "no-store" })
      .then(function (response) {
        if (!response.ok) throw new Error("Quiz configuration unavailable");
        return response.json();
      })
      .then(function (loadedConfig) {
        if (!loadedConfig || !Array.isArray(loadedConfig.questions) || loadedConfig.questions.length !== 5) {
          throw new Error("Invalid quiz configuration");
        }
        config = loadedConfig;
        if (statusDate && config.eventDate) statusDate.textContent = config.eventDate;
        progressCategory.textContent = config.category;
        bindEvents();
        if (config.isActive === true) {
          if (!quizIsActive) {
            state.currentIndex = 0;
            state.answers = config.questions.map(function () { return null; });
            state.submitted = false;
            state.startedAt = Date.now();
            state.submissionId = newSubmissionId();
            showStart();
          }
        } else {
          state.currentIndex = 0;
          state.answers = config.questions.map(function () { return null; });
          state.submitted = false;
          showComingSoon();
        }
      });
    }

    loadConfig().catch(showError);
    window.setInterval(function () {
      loadConfig().catch(function () {
        // Keep the visible locked state or active quiz usable if a poll fails.
      });
    }, 30000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initQuiz);
  } else {
    initQuiz();
  }
}());
