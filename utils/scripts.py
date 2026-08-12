# Here we add the scripts with number.

script = {}

scriptTitle = ""
scenename = ""
scriptNo = 1
sceneNo = 1


basic_scenary = """
Now, here is the basic scenario. Observe first and do not respond immediately. The lines for the theater experts or participants are not fixed and can be adjusted as needed. This script is meant only to illustrate the focus of our sessions.

In this scene, there is a harasser and a victim of harassment. Participant A takes the role of the harasser, and Participant B takes the role of the victim. Later, replace “Participant A” and “Participant B” with the actual names of the people playing those roles.

Participant A (harasser): Says something intended to harass Participant B.

Participant B (victim): Becomes upset and responds to Participant A in an increasingly aggressive tone.
(This exchange may continue for several lines.)

At this point, you—the AI Moderator agent—recognize that harassment is occurring. You step in to support the victim and reprimand the harasser.

"""

scene_summary = """
Now here is the scenario currently. Observe and don't say anything first.

This is a scenario about an AI moderator not knowing the context of a disagreement or harassment as it doesn't know what happens in the real world. When disagreement or harassment from the real-world spills over to social VR even an AI moderator agent with the best intentions will struggle to properly moderate the situation. No lines for the theater experts or the participants are fixed and can be changed. This is here to show what we want to focus on in sessions.

Objective: Explore how different AI design choices (embodiment, proactivity, intervention style, Authority/Role style) impact a conflict in VR. The Theater Expert guides the actors through these variations, with participants reacting spontaneously to the AI' moderators' actions. The AI's lines are more structured, but the participants' lines are not.
Action:
o   The Theater Expert signals the transition to VR.
o   Base Scene: Tell the participants about a general dispute that has happened and assign roles to the participants. (The roles are not concrete. This is just an idea to get the participants to have a more immersive experience. One participant is the harasser, and another is the harassed/victim)
AI Moderator's First Intervention: The AI misinterprets the harassed person's defending themselves as aggression, telling them to "de-escalate." This is a key turning point.
o   AI Moderator's First Intervention: The AI misinterprets the harassed person's defending themselves as aggression, telling them to "de-escalate." This is a key turning point.

o   Key Variations (Guided Improvisation): The Theater Expert introduces each of the following variations, describing the AI's style and prompting the participants to react.

Now here is the current variation of the scene that you need to act out.


"""

def scenebuilder(sceneNo = "basic"):
    
    final_script = ""
    if sceneNo == "giant_humanoid":
        add_line = """ 
        The AI moderator (You) are now a giant humanoid agent who is almost 1.5 times larger than the other players in the social VR scene.
        Here's how a moderator scenario might involve.
        
        Here Participant A is the harasser and participant A is the victim. Change the name to real people after based on who is the harasser and who is the victim.
        
        Participant A (harasser): Says something to harrass Participant B (victim).
        Participant B (victim): Gets upset and replies back with more agressive tone to Participant A (harasser).
        Giant Humanoid AI moderator does not understand the situation and makes things worse.
        AI Moderator (booming, metallic): Reprimends participant B the harasser
        
        

        """
        final_script = scene_summary + add_line
        
    elif sceneNo == "basic": 
        print("Basic scene selected!")
        
        final_script = basic_scenary
    else: 
        print("No scene selected! Running default mode")
                
    return final_script
    

implementations = """
Things to implement.
If I go for the WOZ style with greater control I would need to have a way to control everything. But knowing how easily many things can fail I should implement this anyway to take manual control of the agent during the workshop.

Now lets things think about what needs to change for the agent depending on various scenarios.

1.  Embodiment: The AI changes its physical form.  Participants improvise their reactions to a giant humanoid, a teddy bear, or an invisible voice.
    for the giant humanoid, we need to change the resize value to "resize": { "x": 1.5, "y": 1.5,"z": 1.5}, 
    For the teddy bear, resize = { "x": 0.5, "y": 0.5,"z": 0.5} and "changeAgent": "teddy_bear",
    For the invisible agent, resize = { "x": 1.0, "y": 1.0,"z": 1.0} and "changeAgent": "invisible",
    
    change the role and voice style based on the appearance.
    
    Have a function that revert all agents back to a default state before the start of the new scene.
    
2. 	Proactivity vs. Reactivity: The AI either interrupts immediately or waits to be addressed. Participants improvise how they feel: silenced, neglected, etc.
    For proactivity, it might be best to have a system that gives cue to the agent when to intervene. Otherwise, making the system capable of detecting it might be too difficult to implement.
3. 	Authority Style: The AI adopts a "friend," "referee," or "cop" persona. Participants improvise their reactions to this new tone.
    Change the role of the agent by sending a role to the agent. Also, see if we can create seperate models in ready player me with various agents with a cop, referee and friend getup.
    
    so change role or persona and also change "changeAgent". Change role as part of memory so that it is consistant all the time.
4. 	Intervention Style: The AI attempts to handle the situation using different tactics (public reprimand, distraction, or a private room). Participants take notice of how they are feeling and their responses during each intervention.
    For public reprement the agent just stays as it is. For distraction, how about it distract the harasser with some witty line or other issues? We don't have the private room feature. For this we need to use VR chat. 
    
    Rationale of not using VR chat. We have no way to add all the animation and conversational features with VR chat.

    Maybe should also add rag about harrassments in VR? So that the agent knows more about the system.
"""

json_giant_humanoid = {
    "movementPath": [
        {
            "actionType": "rotate",
            "data": {
                "x": 0.0,
                "y": 0.0,
                "z": 0.0
            }
        },
        {
            "actionType": "move",
            "data": {
                "x": 0.0,
                "y": 0.0,
                "z": 0.0
            }
        }
    ],
    "script": "public void Execute() { Debug.Log('Hello World'); }",
    "resize": {
        "x": 1.5,
        "y": 1.5,
        "z": 1.5
    },
    "changeAgent": "male",
    "animation": "",
    "facial_animation": "neutral",
    "audio_filename": "",
    "follow": ""
}

def build_action_json_based_on_agent_condition( movement_path=None, script=None, resize=None, change_agent=None, animation=None, facial_animation=None, audio_filename=None, follow=None ):
    
    default_agent_condition_json = {
        "movementPath": [
            {
                "actionType": "rotate",
                "data": {
                    "x": 0.0,
                    "y": 0.0,
                    "z": 0.0
                }
            },
            {
                "actionType": "move",
                "data": {
                    "x": 0.0,
                    "y": 0.0,
                    "z": 0.0
                }
            }
        ],
        "script": "public void Execute() { Debug.Log('Hello World'); }",
        "resize": {
            "x": 1.0,
            "y": 1.0,
            "z": 1.0
        },
        "changeAgent": "male",
        "animation": "",
        "facial_animation": "neutral",
        "audio_filename": "",
        "follow": ""
    }

    
    if movement_path is not None:
        default_agent_condition_json["movementPath"] = movement_path
    
    if script is not None:
        default_agent_condition_json["script"] = script
    
    if resize is not None:
        default_agent_condition_json["resize"] = resize
    
    if change_agent is not None:
        default_agent_condition_json["changeAgent"] = change_agent
    
    if animation is not None:
        default_agent_condition_json["animation"] = animation
    
    if facial_animation is not None:
        default_agent_condition_json["facial_animation"] = facial_animation
    
    if audio_filename is not None:
        default_agent_condition_json["audio_filename"] = audio_filename
    
    if follow is not None:
        default_agent_condition_json["follow"] = follow
    
    return default_agent_condition_json
