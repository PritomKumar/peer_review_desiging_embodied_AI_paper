STATE = ["running", "paused"]


class ExperimentController:
    def __init__(
        self,
        state: str = "paused",
        participant_id: int = None,
        trial_id: int = None,
        topic: str = None,
        session_id: int = None,
        knowledge: bool = False,
        emotion: bool = False,
    ):
        self.state = state
        self.participant_id = participant_id
        self.trial_id = trial_id
        self.topic = topic
        self.session_id = session_id
        self.knowledge = knowledge
        self.emotion = emotion

    def change_state(self, new_state: str):
        self.state = new_state

    def change_experiment(
        self,
        participant_id: int,
        trial_id: int,
        topic: str,
        session_id: int,
        emotion: bool,
    ):
        self.participant_id = participant_id
        self.trial_id = trial_id
        self.topic = topic
        self.session_id = session_id
        self.emotion = emotion
